// Calculs purs du parcours d'import (aucun accès au DOM) : calibration, zoom, méthode, diagnostics.
// L'affichage est fait par plan-import.js ; ces fonctions sont testées par tests/js/import-ui.test.js.

export const MIN_GAP_PX = 5;          // même seuil que plan_import/calibration.py
export const MAX_ZOOM = 12;

const fr = (value, digits) => value.toLocaleString("fr-FR", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export function pixelGap(points) {
  if (points.length !== 2) return null;
  const [[x1, y1], [x2, y2]] = points;
  return Math.hypot(x2 - x1, y2 - y1);
}

// État de la calibration à deux points. `ready` est la seule situation où l'import métrique peut partir ;
// `blocked` signale une saisie commencée mais inutilisable (bouton d'import désactivé).
export function calibrationState(points, rawDistance) {
  const text = String(rawDistance ?? "").trim(), metres = Number(text.replace(",", "."));
  const gap = pixelGap(points), typed = text !== "";
  const validDistance = typed && Number.isFinite(metres) && metres > 0;
  const base = { gap, metres: validDistance ? metres : null, ready: false, blocked: true, invalidDistance: typed && !validDistance, shortGap: false };
  if (!points.length && !typed)
    return { ...base, blocked: false, code: "empty", message: "Cliquez les deux extrémités d’une cote connue sur l’image." };
  if (!points.length)
    return { ...base, code: "no-points", message: "Placez les deux extrémités de la cote sur l’image." };
  if (points.length === 1)
    return { ...base, code: "one-point", message: "Premier point placé. Cliquez la seconde extrémité." };
  if (gap < MIN_GAP_PX)
    return { ...base, shortGap: true, code: "short", message: `Écart de ${fr(gap, 1)} px : il faut au moins ${MIN_GAP_PX} px. Choisissez une cote plus longue.` };
  if (!typed)
    return { ...base, code: "no-distance", message: "Indiquez la longueur réelle de ce segment, en mètres." };
  if (!validDistance)
    return { ...base, code: "bad-distance", message: "La cote doit être un nombre de mètres strictement positif." };
  return { ...base, ready: true, blocked: false, code: "ready", metresPerPixel: metres / gap,
    message: `1 px = ${fr(metres / gap * 100, 2)} cm. Vous pouvez valider et publier.` };
}

export function gapLabel(gap) {
  return gap === null ? "—" : `${fr(gap, 1)} px`;
}

// ---------- vue (zoom et déplacement) ----------
// La vue est {k, x, y} : agrandissement et translation en pixels d'écran, origine au coin haut-gauche du cadre.
export function clampView(view, size) {
  const k = Math.min(MAX_ZOOM, Math.max(1, view.k));
  const limit = (offset, length) => Math.min(0, Math.max(length - length * k, offset));
  return { k, x: limit(view.x, size.width), y: limit(view.y, size.height) };
}

// Agrandit autour du point d'écran `at` (relatif au cadre) : ce point reste sous le curseur.
export function zoomAt(view, factor, at, size) {
  const k = Math.min(MAX_ZOOM, Math.max(1, view.k * factor)), ratio = k / view.k;
  return clampView({ k, x: at.x - (at.x - view.x) * ratio, y: at.y - (at.y - view.y) * ratio }, size);
}

// ---------- méthode réellement exécutée ----------
export function methodInfo(analysis, requested = "auto") {
  if (!analysis) return null;
  const revision = analysis.model_revision, model = !!analysis.checkpoint_sha256;
  const seconds = (analysis.inference_seconds ?? 0) + (analysis.postprocess_seconds ?? 0);
  const detail = [`révision ${revision}`];
  if (analysis.selected_resolution) detail.push(`résolution ${analysis.selected_resolution} px`);
  if (seconds > 0) detail.push(`${fr(seconds, 1)} s de calcul`);
  if (revision === "trace")
    return { kind: "trace", title: "Tracé manuel sur l’image", detail: detail.join(" · "),
      confidence: "Aucune détection automatique : chaque élément vient de votre tracé." };
  if (!model)
    return { kind: "opencv", title: "Lecture des traits du dessin (OpenCV)", detail: detail.join(" · "),
      confidence: "Tracé mesuré sur l’image. Cette méthode ne calcule pas de score de fiabilité." };
  return { kind: "cnn", detail: detail.join(" · "),
    title: requested === "auto" ? "Modèle de repli CubiCasa5K" : "Modèle CubiCasa5K",
    confidence: requested === "auto"
      ? "La lecture des traits n’a pas suffi : le réseau de neurones a pris le relais. Ses scores sont des sorties du modèle, pas une garantie."
      : "Détection par réseau de neurones. Ses scores sont des sorties du modèle, pas une garantie." };
}

// Texte d'infobulle d'une détection. Le score conventionnel 1 des méthodes sans modèle n'est jamais montré.
export function detectionTitle(candidate, label, analysis) {
  if (candidate.edited) return `${label} · correction manuelle`;
  if (!analysis.checkpoint_sha256) return `${label} · tracé mesuré`;
  const score = candidate.score < 1 ? ` · score du modèle ${fr(candidate.score, 2)}` : "";
  return `${label} · ${candidate.label}${score}`;
}

export function waitMessage(mode) {
  return {
    auto: "Lecture des traits du dessin (OpenCV). Si elle ne suffit pas, le modèle CubiCasa5K prend le relais : comptez alors jusqu’à deux minutes.",
    bands: "Lecture des traits du dessin (OpenCV).",
    cnn: "Détection par le modèle CubiCasa5K : jusqu’à deux minutes sur un processeur.",
    trace: "Préparation de l’image pour le tracé manuel.",
  }[mode] ?? "Analyse de l’image.";
}

// ---------- diagnostics ----------
// Regroupe les messages identiques et sépare erreurs bloquantes et avertissements.
export function splitDiagnostics(items = []) {
  const groups = { error: new Map(), warning: new Map() };
  for (const item of items) {
    const group = groups[item.severity === "warning" ? "warning" : "error"];
    group.set(item.message, (group.get(item.message) ?? 0) + 1);
  }
  const list = (map) => [...map].map(([message, count]) => ({ message, count }));
  return { errors: list(groups.error), warnings: list(groups.warning) };
}

export function plural(count, one, many = one + "s") {
  return `${count} ${count > 1 ? many : one}`;
}

// ---------- géométrie ajustée ----------
// Contour des rectangles d'un aperçu en pixels, sans les coutures : deux rectangles accolés forment un même
// espace, leur bord commun n'est pas une cloison et n'est donc pas tracé. Renvoie des segments [x1,y1,x2,y2].
export function outline(rects, tolerance = 1.5) {
  const segments = [];
  const cut = (from, to, covered) => {                       // retire les intervalles couverts de [from, to]
    const free = [];
    let start = from;
    for (const [a, b] of covered.sort((p, q) => p[0] - q[0])) {
      if (a > start + 1e-9) free.push([start, Math.min(a, to)]);
      start = Math.max(start, b);
    }
    if (start < to - 1e-9) free.push([start, to]);
    return free;
  };
  rects.forEach(([x, y, xx, yy], i) => {
    const others = rects.filter((_, j) => j !== i);
    const edges = [
      { fixed: x, from: y, to: yy, vertical: true, facing: (o) => o[2], lo: (o) => o[1], hi: (o) => o[3] },
      { fixed: xx, from: y, to: yy, vertical: true, facing: (o) => o[0], lo: (o) => o[1], hi: (o) => o[3] },
      { fixed: y, from: x, to: xx, vertical: false, facing: (o) => o[3], lo: (o) => o[0], hi: (o) => o[2] },
      { fixed: yy, from: x, to: xx, vertical: false, facing: (o) => o[1], lo: (o) => o[0], hi: (o) => o[2] },
    ];
    for (const edge of edges) {
      const covered = others.filter((o) => Math.abs(edge.facing(o) - edge.fixed) <= tolerance)
        .map((o) => [Math.max(edge.from, edge.lo(o)), Math.min(edge.to, edge.hi(o))]).filter(([a, b]) => b > a);
      for (const [a, b] of cut(edge.from, edge.to, covered))
        segments.push(edge.vertical ? [edge.fixed, a, edge.fixed, b] : [a, edge.fixed, b, edge.fixed]);
    }
  });
  return segments;
}

// ---------- hypothèses de la maquette ----------
// Ce que la 3D montre sans que l'image l'ait fourni : hauteurs par défaut et orientation.
export function assumptions(plan) {
  if (!plan) return [];
  const distinct = (values) => [...new Set(values.map((v) => fr(v, 2)))].join(" ou ");
  const of = (kind) => plan.openings.filter((o) => o.kind === kind);
  const list = [{ label: "Hauteur des murs", value: `${fr(plan.wall_height, 2)} m`,
    note: "Valeur par défaut : une image en plan ne donne aucune hauteur." }];
  const doors = of("door"), windows = of("window");
  if (doors.length) list.push({ label: "Hauteur des portes", value: `${distinct(doors.map((o) => o.height))} m`, note: "Valeur par défaut." });
  if (windows.length) list.push({ label: "Fenêtres", value: `${distinct(windows.map((o) => o.height))} m de haut, allège à ${distinct(windows.map((o) => o.sill))} m`,
    note: "Valeurs par défaut." });
  const angle = plan.north_angle_deg ?? 0;
  list.push(plan.orientation_status === "known"
    ? { label: "Nord", value: `${fr(angle, 0)}° par rapport au haut de l’image`, note: "Orientation renseignée." }
    : { label: "Nord", value: angle ? `supposé à ${fr(angle, 0)}°` : "supposé en haut de l’image",
      note: "Orientation non lue sur l’image : à corriger avant toute étude d’ensoleillement ou thermique." });
  return list;
}
