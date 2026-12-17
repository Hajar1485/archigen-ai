# Conformité architecturale marocaine

## Journal de phase 1

- Base locale `4455cd5` après récupération d’`origin/main`, qui intègre la PR CV et les travaux 3D V1 et V2.
- Catalogue `1.0.0` constitué à partir des textes diffusés par les agences urbaines. Le décret royal n° 186-66 modifie l’article 2 de l’annexe du décret n° 2-64-445 et précise les points d’eau. Les seuils utilisés proviennent des autres articles de l’annexe. [Version avec amendement](https://aust.ma/sites/default/files/2019-03/R%C3%A8glement%20g%C3%A9neral_performance_%C3%A9nergitique_constructions.pdf)
- La loi n° 12-90 abroge le dahir de 1952 (art. 87) et maintient le renvoi aux dispositions correspondantes (art. 88). L’arrêté de 1953 reste publié par les agences urbaines. L’application de ce texte au dossier doit être confirmée, y compris les dérogations et dispositions locales. [Loi n° 12-90](https://www.autt.ma/DocumentsAUT/Reglementations/Dahirs/BO_4159_Fr_Loi_N12_90.pdf) · [Arrêté de 1953](https://www.auo.org.ma/Textes/9%20mars%201953%20.pdf)
- Les résultats du profil social portent sur le recueil administratif annexé à la circulaire et sur les projets couverts par ce recueil. La lettre traite des conflits avec les documents d’urbanisme ou règlements communaux. [Circulaire n° 06362](https://aute.gov.ma/s/a/library/2023-11-01/b6e57d0a-8554-45d5-8c74-13dff3829db8.pdf)
- L’agence de Kénitra publie l’inventaire des plans homologués et la procédure de délivrance de la note parcellaire. Le règlement et le zonage à jour de la parcelle restent à établir. [Inventaire AUKSS](https://www.auks.ma/wp-content/uploads/2024/01/Etat-etudes-urbaines-2023.pdf) · [Note de renseignements](https://www.auks.ma/wp-content/uploads/2019/11/Note-de-renseignement_compressed.pdf)

## Utilisation

`evaluate(plan, context)` accepte un `common.schema.Plan` ou le dictionnaire issu du JSON canonique V1.0/V1.1. Pour une réponse API, prendre sa clé `plan`. Un aperçu `calibration_required` reçoit un résultat `PLAN-SCALE`. La fonction laisse le Plan et le contexte intacts. `load_catalogue()` et `rules_for(profile)` exposent les sources et seuils du [catalogue versionné](../architectural_compliance/regulations.ma.json).

```python
from architectural_compliance import Context, Measurement, Profile, SpaceEvidence, evaluate

context = Context(
    profile=Profile.ECONOMIC,
    applicability_reference=reference_de_l_acte_de_zonage,
    coast_distance_km=Measurement(value=12, provenance=source_de_la_distance),
    principal_space_id="living",
    spaces={"living": SpaceEvidence(
        provenance=reference_de_la_coupe,
        ceiling="flat",
        ceiling_height=Measurement(value=2.65, provenance=reference_de_la_coupe),
    )},
)
resultats_json = evaluate(plan, context).model_dump_json(indent=2)
```

- Choisir `individual`, `economic` ou `social` selon le dossier. Renseigner `applicability_reference` avec l’acte de zonage, la référence du programme social ou la confirmation de l’application de l’arrêté de 1953. Le profil social compare au recueil administratif. Le catalogue distingue sa portée de celle des textes réglementaires. Si plusieurs textes s’appliquent, exécuter chaque profil pertinent et instruire leur articulation. Déclarer les espaces concernés par une dérogation ou une configuration particulière dans `special_spaces`.
- Les aires viennent des rectangles de sol utile et de leur union par espace physique selon `import_metadata.spaces`. Les règles de largeur exigent des faces intérieures. Signaler `wall_centerline` ou `unknown` si cette convention ne vaut pas. Pour un local irrégulier, fournir les largeurs utiles minimale et, lorsque pertinente, moyenne. Les rangs réglementaires se renseignent avec `principal_space_id` et `first_secondary_space_id`. Si le rang ou l’exception manque, un résultat déterminé reste possible lorsque toutes les variantes conduisent au même verdict.
- Les hauteurs libres viennent des preuves par espace, avec type de plafond et mesures au sol fini. Pour un plafond incliné dans une pièce habitable, `ceiling_height` est la moyenne et `ceiling_low` le point bas. Les hauteurs globales des murs et les valeurs `assumed` laissent ces contrôles indéterminés. Les distances à la côte proviennent du dossier. La rédaction du décret économique « sur une profondeur de 25 km » est appliquée jusqu’à 25 km inclus. L’arrêté de 1953 dit « à moins de 25 kilomètres ».
- Les baies retenues pour l’éclairement sont les fenêtres rattachées au local sur une paroi qui donne à l’extérieur, y compris une cour à ciel ouvert correctement représentée. Fournir `openings_inventory_reference` après revue de l’inventaire et des rattachements. Pour un import, fournir les cotes vérifiées entre maçonneries par identifiant de fenêtre dans `windows`. Pour la génération, `generated_window_dimensions_reference` permet d’utiliser les dimensions explicites de conception après confirmation de leur provenance. Signaler un éclairement en second jour via `borrowed_light` pour examen.
- Activer `article_46_applies` après vérification des périmètres, de l’affectation du sol et du caractère privé du bâtiment. Fournir des mesures issues du plan topographique et du plan de masse. Les retraits sont mesurés aux limites légales et à l’emprise de la voie riveraine. Pour l’art. 34 du décret d’application, confirmer les dérogations avec `article_34_derogations` (`[]` en leur absence). Le champ `site` du Plan représente un rectangle de dessin.

Chaque résultat porte l’identifiant de la règle et de l’élément, la mesure et l’exigence lorsqu’elles sont déterminées, l’unité, le comparateur, la source et la correction proposée. `COMPLIANT` et `NON_COMPLIANT` qualifient un contrôle précis. `NOT_VERIFIABLE` demande une preuve ou l’examen d’un cas particulier. `NOT_APPLICABLE` signale qu’une condition du contrôle est écartée. Les contrôles d’entrée du Plan ont une référence réglementaire vide.

## Seuils contrôlés

| Règle | Seuil ou condition | Référence officielle |
| --- | --- | --- |
| IND-AREA | Pièce d’habitation ≥ 9 m² | [Arrêté 1953, art. 1][av] |
| IND-HEIGHT, IND-HEIGHT-LOW | 2,80 m à moins de 25 km de la côte, 3 m au-delà ou à 25 km. Au point bas d’un plafond incliné ≥ 2,60 m | [Arrêté 1953, art. 1–2][av] |
| IND-SERVICE-HEIGHT, IND-HALL-HEIGHT | Cuisine et dépendances visées 2,80 ou 3 m selon la zone, réduction à 2,25 m avec ventilation au ras du plafond. Dégagement ≥ 2,25 m | [Arrêté 1953, art. 3–4][av] |
| IND-VENT | Ventilation à 0,30 m au plus du plafond dans les locaux visés | [Arrêté 1953, art. 1 et 3][av] |
| ECO-AREA | Pièce principale ≥ 12 m², autres pièces d’habitation ≥ 9 m² | [Annexe 2-64-445, art. 5][eco] |
| ECO-WIDTH, ECO-WIDTH-LOW | Largeur utile ≥ 2,35 m. Si largeur moyenne, point le plus étroit ≥ 2,20 m | [Annexe 2-64-445, art. 4][eco] |
| ECO-HEIGHT, ECO-HEIGHT-LOW, ECO-SERVICE-HEIGHT | Habitation ≥ 2,60 m sur la bande de 25 km et ≥ 2,80 m hors bande. Point bas d’un plafond incliné ≥ 2,25 ou 2,45 m. Service ≥ 2,25 m | [Annexe 2-64-445, art. 3][eco] |
| ECO-KITCHEN-AREA, ECO-KITCHEN-WIDTH | ≥ 5 m² ou ≥ 4 m² avec cour ou loggia liée ≥ 2 m². Plus petite dimension ≥ 1,70 m | [Annexe 2-64-445, art. 5][eco] |
| ECO-BATH-AREA, ECO-WC-AREA | Salle d’eau ≥ 1,30 m² et WC ≥ 0,85 m² | [Annexe 2-64-445, art. 5][eco] |
| ECO-LIGHT | Baies ≥ 10 % de la surface de la pièce et ≥ 1 m² au total. Chaque côté d’une baie admissible ≥ 0,35 m | [Annexe 2-64-445, art. 7][eco] |
| ECO-WC-LINK, ECO-KITCHEN-VENT | Aucune liaison directe WC vers pièce habitable ou cuisine. Conduit de cuisine ≥ 0,02 m² (2 dm²) | [Annexe 2-64-445, art. 9, 5° et art. 10][eco] |
| SOC-DWELLING-AREA, SOC-AREA | Hors œuvre ≥ 30 m². Pièce principale ≥ 12 m², première pièce secondaire ≥ 9 m² et suivantes ≥ 7 m² | [Circulaire 06362, II.4][soc] |
| SOC-WIDTH, SOC-WIDTH-LOW, SOC-KITCHEN-WIDTH | Pièce d’habitation ≥ 2,30 m. Si largeur moyenne, point le plus étroit ≥ 2,20 m. Cuisine ≥ 1,70 m | [Circulaire 06362, II.3][soc] |
| SOC-HEIGHT, SOC-HEIGHT-LOW, SOC-SERVICE-HEIGHT | Habitation ≥ 2,60 m, point bas sous plafond incliné ≥ 2,25 m, service ≥ 2,25 m | [Circulaire 06362, II.2][soc] |
| SOC-KITCHEN-AREA | ≥ 4 m² ou ≥ 3,50 m² avec cour liée ou loggia liée ≥ 2 m² | [Circulaire 06362, II.4][soc] |
| SOC-BATH-AREA, SOC-WC-AREA | Salle d’eau ≥ 1,30 m² ou ≥ 2,15 m² avec WC intégré. WC séparé ≥ 0,85 m² | [Circulaire 06362, II.4][soc] |
| SOC-LIGHT | Baies ≥ 10 % de la surface de la pièce et ≥ 0,90 m² au total | [Circulaire 06362, II.6][soc] |
| SITE-ROAD, SITE-BOUNDARY | Recul ≥ 10 m de l’emprise de la voie publique riveraine et ≥ 5 m des limites séparatives | [Loi 12-90, art. 46][urbanisme] |
| SITE-PARCEL, SITE-FOOTPRINT, SITE-BUILDING-HEIGHT | Parcelle ≥ 10 000 m², emprise ≤ 2 % de la parcelle plafonnée à 800 m², hauteur superstructures comprises ≤ 8,50 m, sous réserve de dérogation | [Décret 2-92-832, art. 34–36][application] |

[av]: https://www.auo.org.ma/Textes/9%20mars%201953%20.pdf
[eco]: https://aust.ma/sites/default/files/2019-03/R%C3%A8glement%20g%C3%A9neral_performance_%C3%A9nergitique_constructions.pdf
[soc]: https://aute.gov.ma/s/a/library/2023-11-01/b6e57d0a-8554-45d5-8c74-13dff3829db8.pdf
[urbanisme]: https://www.autt.ma/DocumentsAUT/Reglementations/Dahirs/BO_4159_Fr_Loi_N12_90.pdf
[application]: https://www.sgg.gov.ma/BO/bo_fr/1993/bo_4225_fr.pdf

## Périmètre à compléter

| Sujet | Donnée ou règle restant à instruire |
| --- | --- |
| Kénitra | Règlement homologué applicable et zonage cadastral de la parcelle. Les reculs et l’emprise de l’art. 46 visent un autre champ géographique que les parcelles soumises au plan d’aménagement de la ville. |
| Arrêté de 1953 | Vérification au dossier des textes locaux, balcons intérieurs, WC sous escalier et dérogations. Le statut enregistré reste `regulatory_reference_to_confirm`. |
| Décret 2-64-445 et circulaire 06362 | Composition complète du logement, points d’eau de l’art. 2 modifié, ventilation des sanitaires et locaux mixtes dans le profil économique, cotes des portes et escaliers, position des baies, second jour et accès extérieurs. Les règles de lotissement et d’implantation par sous-type, ainsi que les ratios COS/CES des opérations sociales, demandent les données de l’opération. |
| Incendie et panique | Classement, niveaux, évacuation, desserte et caractéristiques des ouvrages. [Décret 2-14-499](https://aute.gov.ma/s/a/library/2023-11-01/0442b0fa-5a91-414d-b591-bba7794361fe.pdf) |
| Thermique | Zone climatique, enveloppe et performances des composants. [Décret 2-13-874](https://anre.ma/wp-content/uploads/2020/09/Decret_n_2-13-874.pdf) |
| Structure et parasismique | Étude structurelle et données de sol, hors évaluation de cette phase. |

## Exemple de résultats

Sur un passage du programme `example_requirements.json` au générateur avec un contexte économique d’essai et un inventaire des baies documenté, le séjour a produit ces contrôles.

| Règle | Statut | Mesure | Exigence | Suite |
| --- | --- | --- | --- | --- |
| ECO-AREA | COMPLIANT | 22,9848 m² | ≥ 12 m² | Aucune correction pour ce contrôle |
| ECO-LIGHT | NON_COMPLIANT | 1,80 m² | ≥ 2,29848 m² | Augmenter la surface cumulée des fenêtres admissibles |
| ECO-HEIGHT | NOT_VERIFIABLE | Indéterminée | Indéterminée | Fournir la coupe et établir la distance à la côte |
| ECO-KITCHEN-WIDTH | NOT_APPLICABLE | — | — | Le séjour est hors du champ de ce contrôle |

Les JSON importés locaux `cv-browser-plan.json` et `cv-drawn-plan.json` ont aussi été lus. Les fonctions non identifiées y rendent les contrôles concernés indéterminés. Le test du parcours image réutilise le convertisseur du dépôt avec deux pièces dont les fonctions sont connues. Les surfaces sont alors exploitables et les hauteurs par défaut restent indéterminées.

## Vérification

- Python `pytest -q -rs` dans `.venv` avec les dépendances CV de `.venv-cv/Lib/site-packages` ajoutées au chemin Python pour ce lancement. **241 tests réussis**, dont 39 contrôles automatisés de conformité. Dans `.venv` seule, 237 tests réussissent et les 4 tests CV optionnels sont ignorés.
- JavaScript `node --test tests/js/*.test.js`. **17 tests réussis**.
- Jalons locaux `a697924` pour les sources et `bb22aeb` pour le moteur et ses tests. Le tableau couvre les 36 règles uniques du catalogue 1.0.0.

## Préparation de la phase 2

Le catalogue fournit les profils, statuts juridiques et seuils nécessaires pour dériver des contraintes typées. Le rapport fournit l’espace, les mesures, la référence et le motif pour expliquer une proposition. Les règles à seuil fixe sont directement exploitables une fois leur applicabilité établie. Les seuils conditionnels demandent des données sur la parcelle, les rangs, les exceptions et la géométrie à préserver. La future intégration devra modéliser ces conditions dans le solveur, traiter les contraintes incompatibles et définir la distance entre la demande et les propositions.
