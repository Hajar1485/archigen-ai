# Phase 2 — Habitat économique

La génération et l’import acceptent `MA_HABITAT_ECONOMIQUE` (alias `economic`) et `NONE`. L’absence du champ conserve le parcours et le format historiques. Le profil économique dépend d’une désignation officielle de la zone du projet. L’API recueille la référence déclarée dans le dossier. Les 36 contrôles du catalogue 1.0.0 et les autres profils d’évaluation de phase 1 restent disponibles dans le moteur Python.

## API

**Génération** — `POST /api/plan/generate` accepte `regulatory_profile` dans le JSON et un objet `regulatory_context`.

```json
{
  "text": "Maison de plain-pied avec un séjour, une chambre de 6 m² et une cuisine de 3 m².",
  "regulatory_profile": "MA_HABITAT_ECONOMIQUE",
  "regulatory_context": {
    "applicability_reference": "<référence de l'acte définissant la zone>",
    "coast_distance_km": {"value": 40, "provenance": "<mesure du dossier>"},
    "requested_ceiling_height": 2.4
  }
}
```

`applicability_reference` est requise avant l’extraction du programme. La distance à la côte est facultative et doit être vérifiée pour activer la hauteur minimale des pièces habitables. `requested_ceiling_height` permet de fournir la hauteur directement et prime sur la valeur extraite du texte. Le séjour unique est retenu comme pièce principale. En présence de plusieurs candidats, envoyer `principal_space_id`.

**Import** — `POST /api/plan/import` reçoit les mêmes noms de champs en multipart, avec `regulatory_context` encodé en chaîne JSON. Il accepte le [contexte de preuves de phase 1](conformite-architecturale.md#utilisation), notamment `principal_space_id` pour l’espace physique, `spaces` pour les usages et hauteurs vérifiés, et `windows` pour les cotes de baie vérifiées. L’évaluation attend un plan calibré. L’API laisse les coordonnées et le JSON du plan importé intacts. Les valeurs de hauteur issues des défauts du convertisseur restent `NOT_VERIFIABLE`. En l’absence de référence de zonage, les règles économiques sont indéterminées.

Le plan reste au niveau `plan`. L’objet `regulation` fournit le profil, la version du catalogue, le programme initial, le programme corrigé, les ajustements sourcés, la conformité, les corrections recommandées et les informations manquantes. Sur import, les champs relatifs aux programmes de génération sont vides. Pour une génération réussie, `envelope` donne l’emprise réelle et les limites saisies. Les réponses 422 incluent `error.regulation` et, en cas d’infaisabilité, `error.alternatives`.

## Contraintes actives

| Contrôle | Mise en œuvre |
| --- | --- |
| `ECO-AREA`, `ECO-WIDTH` | Surface par rang et côtés utiles des pièces habitables, avec minima arrondis au-dessus sur la grille de 2 cm. |
| `ECO-KITCHEN-AREA`, `ECO-KITCHEN-WIDTH` | Surface et côtés utiles d’une cuisine sans cour ni loggia modélisée. |
| `ECO-BATH-AREA`, `ECO-WC-AREA` | Surface des salles d’eau et WC identifiés dans le programme. |
| `ECO-HEIGHT`, `ECO-SERVICE-HEIGHT` | Hauteur libre à plafond horizontal. La hauteur des pièces habitables dépend de la distance vérifiée à la côte. |
| `ECO-LIGHT` | Le solveur vérifie qu’une baie en façade peut atteindre la surface et les dimensions requises. Le générateur dimensionne chaque baie puis le moteur contrôle le JSON produit. |
| `ECO-WC-LINK` | Une demande d’ouverture directe du WC sur une pièce habitable ou la cuisine devient une adjacence avec cloison. Le dégagement dessert le WC. |

Les limites maximales explicites de l’enveloppe et des pièces sont conservées. La surface totale cible reste un objectif d’optimisation. L’optimisation compare un ensemble borné de dispositions à bandes et minimise les écarts aux surfaces demandées initialement. Chaque candidat est contrôlé sur sa géométrie et ses résultats réglementaires avant publication. Si aucune variante vérifiée n’est trouvée, la réponse l’indique et propose des pistes de révision. Une limite de temps ou la topologie à bandes peuvent laisser d’autres implantations à étudier.

## Exemples vérifiés

| Demande ou mesure initiale | Résultat |
| --- | --- |
| Chambre de 6 m² à largeur minimale de 1,80 m | Exigences corrigées à 9 m² et 2,35 m. La largeur construite atteint au moins 2,36 m sur la grille. |
| Cuisine de 3 m² à profondeur minimale de 1,40 m | Exigences corrigées à 5 m² et 1,70 m. |
| Hauteur de 2,40 m à 40 km de la côte, distance vérifiée | Hauteur de conception corrigée à 2,80 m. |
| Baie du séjour de 1,50 × 1,20 m dans un passage du programme exemple | Baie agrandie à 1,92 × 1,20 m puis validée sur le plan. |
| Séjour calibré issu du parcours CV de test | `ECO-AREA` indique 10,64 m² mesurés pour 12 m² requis, avec suggestion d’agrandissement. La géométrie reste identique. |
| Enveloppe de 4 × 4 m pour le programme de test | HTTP 422. La somme des minima des pièces dépasse l’enveloppe intérieure. Les alternatives préservent les seuils réglementaires. |

## Contrôles restant à instruire

La ventilation de la cuisine et des sanitaires, les points d’eau, les appareils et la composition complète du logement demandent une description technique. Le moteur signale les preuves manquantes pour les contrôles déjà catalogués. Le générateur ne modélise pas les locaux mixtes, les exceptions de cuisine liées à une annexe, les plafonds inclinés ni l’éclairement en second jour. L’implantation parcellaire, les dérogations, l’incendie, le thermique et la structure relèvent d’autres vérifications.

## Vérification

- **252 tests Python réussis**, dont 11 scénarios de phase 2 utilisant le solveur, le moteur et les parcours API. Les dépendances CV locales ont été chargées pour la passe complète.
- **17 tests JavaScript réussis**. La suite navigateur a aussi validé le visualiseur Three.js sur ordinateur et mobile, ainsi que les deux parcours thermiques. Le test navigateur d’import a utilisé le modèle CV local et a vérifié la calibration, l’affichage 2D/3D, l’export et le traitement d’un fichier invalide.
- Schémas JSON reproductibles avec `python -m common.export_schemas --check`. Implémentation locale `4a12703` sur `feature/architectural-compliance`.
