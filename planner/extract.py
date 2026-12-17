"""Texte en langage naturel -> Requirements, via un LLM local (Ollama)."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from pydantic import ValidationError

from common.requirements_schema import Requirements

OLLAMA_URL = os.getenv("ARCHIGEN_OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("ARCHIGEN_LLM_MODEL", "qwen2.5:7b")

# Sur un processeur sans GPU, le temps de réponse dépend surtout de la longueur de la
# sortie : la consigne demande donc un JSON minimal (champs inconnus omis) et le solveur
# complète les valeurs par défaut (voir planner/solver.py, _spec).
SYSTEM = """Tu extrais le programme d'une maison de plain-pied en JSON strict.
N'invente rien : note uniquement ce que le texte dit.
Champs :
- target_total_area (m2) : surface totale demandée ; si le texte n'en donne pas, estime-la.
- max_building_width, max_building_depth (m) : seulement si le texte donne un terrain ou une dimension maximale.
- rooms : liste de {id, type, target_area, orientation_preference}.
  Types : living, kitchen, corridor, bedroom, bathroom.
  Ids uniques : living, kitchen, hall, bed1, bed2, bath.
  target_area : seulement si le texte donne la surface de CETTE pièce, sinon omets le champ (le solveur choisit).
  orientation_preference (N, NE, E, SE, S, SW, W, NW) : seulement si le texte donne une orientation.
  N'écris ni min_area ni max_area, sauf si le texte donne une fourchette.
- relationships : liste de {room_ids, kind, strength}.
  room_ids contient EXACTEMENT 2 ids : pour relier plus de pièces, écris plusieurs relations.
  kind = "adjacent" (pièces côte à côte) ou "open_space" (pièces ouvertes l'une sur l'autre).
  N'écris une relation que si le texte l'exprime. Aucune relation avec le couloir : le solveur relie déjà chaque pièce au couloir.
  strength = "mandatory" si le texte l'exprime clairement (« ouvert sur », « à côté de »), sinon "preferred".
Réponds uniquement par un JSON compact sur une seule ligne.
Exemple : "Maison de 80 m2, séjour de 25 m2 ouvert sur la cuisine, 2 chambres" ->
{"target_total_area":80,"rooms":[{"id":"living","type":"living","target_area":25},{"id":"kitchen","type":"kitchen"},{"id":"bed1","type":"bedroom"},{"id":"bed2","type":"bedroom"}],"relationships":[{"room_ids":["living","kitchen"],"kind":"open_space","strength":"mandatory"}]}"""

ORIENTATIONS = {"N", "NE", "E", "SE", "S", "SW", "W", "NW"}
KINDS = {"adjacent", "open_space"}
STRENGTHS = {"mandatory", "preferred"}


class ExtractionError(RuntimeError):
    pass


def _chat(messages: list[dict]) -> str:
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM}, *messages],
        "format": "json",
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 1200},
    }).encode()
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            return json.loads(resp.read())["message"]["content"]
    except (urllib.error.URLError, TimeoutError, KeyError) as e:
        raise ExtractionError(
            f"Ollama indisponible ({OLLAMA_URL}, modèle {MODEL}) : {e}") from e


def _clean(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw
        raw = raw.rsplit("```", 1)[0]
    return raw.strip()


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _repair(data) -> tuple[object, list[str]]:
    """Corrige les erreurs fréquentes d'un petit modèle sans le rappeler.

    Chaque rappel coûte plusieurs minutes sur processeur : mieux vaut réparer ce qui
    l'est sans ambiguïté et signaler ce qui est ignoré. Retourne (données, remarques).
    """
    notes: list[str] = []
    if not isinstance(data, dict):
        return data, notes

    ids: set[str] = set()
    rooms = data.get("rooms")
    for room in rooms if isinstance(rooms, list) else []:
        if not isinstance(room, dict):
            continue
        if isinstance(room.get("id"), str):
            ids.add(room["id"])
        name = room.get("id", "?")
        lo, mid, hi = (room.get(k) for k in ("min_area", "target_area", "max_area"))
        if _number(mid) and _number(lo) and lo > mid:
            room["min_area"] = mid
            notes.append(f"{name} : surface minimale ramenée à la surface visée ({mid:g} m²).")
        if _number(mid) and _number(hi) and hi < mid:
            room["max_area"] = mid
            notes.append(f"{name} : surface maximale relevée à la surface visée ({mid:g} m²).")
        lo, hi = room.get("min_area"), room.get("max_area")
        if not _number(mid) and _number(lo) and _number(hi) and lo > hi:
            room["min_area"], room["max_area"] = hi, lo
        orientation = room.get("orientation_preference")
        if orientation is not None and orientation not in ORIENTATIONS:
            room.pop("orientation_preference")
            notes.append(f"{name} : orientation « {orientation} » non reconnue, ignorée.")

    relations = data.get("relationships")
    if isinstance(relations, list):
        kept = []
        for rel in relations:
            pair = rel.get("room_ids") if isinstance(rel, dict) else None
            if not isinstance(pair, list) or len(pair) != 2:
                notes.append(f"Relation ignorée : elle doit lier exactement deux pièces ({pair}).")
            elif pair[0] == pair[1] or not set(pair) <= ids:
                notes.append(f"Relation ignorée : pièces inconnues ou identiques ({pair}).")
            elif rel.get("kind") not in KINDS:
                notes.append(f"Relation ignorée : type « {rel.get('kind')} » inconnu ({pair}).")
            else:
                if rel.get("strength") not in STRENGTHS:
                    rel.pop("strength", None)    # valeur par défaut du schéma : « mandatory »
                kept.append(rel)
        data["relationships"] = kept
    return data, notes


def extract_with_notes(text: str, retries: int = 1, *, regulatory: bool = False) -> tuple[Requirements, list[str]]:
    """Texte -> (programme validé, remarques sur ce qui a été corrigé ou ignoré)."""
    messages = [{"role": "user", "content": text}]
    if regulatory:
        messages.insert(0, {"role": "user", "content":
                            "Pour cette extraction, relève aussi ceiling_height (hauteur libre globale en m), "
                            "min_width et min_depth par pièce si le texte les précise. Utilise wc pour un WC demandé "
                            "séparément, en plus des types habituels. N'invente aucune cote."})
    last_error = ""
    for _ in range(retries + 1):
        raw = _chat(messages)
        try:
            data, notes = _repair(json.loads(_clean(raw)))
            return Requirements.model_validate(data), notes
        except (json.JSONDecodeError, ValidationError) as e:
            last_error = str(e)
            messages += [
                {"role": "assistant", "content": raw},
                {"role": "user",
                 "content": f"JSON invalide : {last_error}\nCorrige et renvoie uniquement le JSON."},
            ]
    raise ExtractionError(f"Extraction impossible : {last_error}")


def extract_requirements(text: str, retries: int = 1) -> Requirements:
    return extract_with_notes(text, retries)[0]
