# Expériences de validation CubiCasa5K

Le checkpoint officiel reste épinglé au SHA-256
`dd20b4e1bf1d670f2125107b079df06958b1ccd36e49a464ab739aeb00b8e7a2`,
avec la révision amont `c34440266665a11f4484eb06cd2e4b7d72ad76c1`.
Le modèle ne reçoit aucun entraînement pendant ces essais. La partition
test reste réservée à l'évaluation finale.

## Protocole

- **VAL10** reprend dans leur ordre les dix plans de l'archive Colab
  `results-val-both-20261204-015445-926295.zip`. Le replay sous
  `370ef9e` a retrouvé exactement les comptages d'origine en contrôlant
  le SHA-256 des dix rasters. Le nouveau calcul CPU à 512 px a reproduit
  le mIoU régions (41,02 %), le mIoU symboles (29,17 %) et le F1 jonctions
  (32,37 %) à l'arrondi affiché.
- **VAL12** est une cohorte disjointe de validation qui contient quatre
  plans par style. La sélection suit les premières entrées de chaque style
  hors VAL10. Les deux reconstructions utilisent les mêmes sorties CPU
  en cache. Ce lot fournit un contrôle de transfert et reste trop petit
  pour estimer une performance de production.
- Les plans images et SVG ont été extraits de l'archive officielle par
  plages d'octets. Le CRC de chaque membre est contrôlé. Les données, le
  cache, les rapports détaillés et les images restent dans `.local-review`.
- L'appariement d'objets est un-à-un à IoU ≥ 0,50. Les fractions de
  rappel ci-dessous portent sur les objets annotés, y compris les cas hors
  périmètre. Les résultats partiels de topologie ne valent pas validation
  d'un plan complet.

## Essais comparés

| Cohorte et configuration | Rappel murs | Rappel pièces | Rappel portes | Rappel fenêtres | Rattachements exacts |
| --- | ---: | ---: | ---: | ---: | ---: |
| VAL10 · baseline `370ef9e` | 34,66 % | 17,19 % | 3,54 % | 10,26 % | 11/16 |
| VAL10 · ajustement global avec rejet strict des axes internes, écarté | 34,66 % | 14,06 % | 2,65 % | 7,69 % | 7/12 |
| VAL10 · topologie `4877f5f`, polygones fixes | 34,66 % | 25,78 % | 7,08 % | 17,09 % | 16/28 |
| VAL10 · bandes murales expérimentales, corroborées, 512 px | 37,12 % | 27,34 % | 7,08 % | 17,09 % | 16/28 |
| VAL12 · baseline `370ef9e`, CPU 512 px | 50,88 % | 32,22 % | 12,35 % | 32,73 % | 26/28 |
| VAL12 · topologie `4877f5f`, CPU 512 px | 50,88 % | 41,11 % | 24,69 % | 41,82 % | 41/43 |
| VAL12 · bandes murales expérimentales, corroborées, 512 px | 51,75 % | 41,11 % | 24,69 % | 41,82 % | 41/43 |
| VAL10 · topo révisée, décodeur officiel, CPU 640 px | 42,33 % | 32,03 % | 11,50 % | 23,93 % | 27/41 |
| VAL12 · topo révisée, décodeur officiel, CPU 640 px | 56,58 % | 44,44 % | 24,69 % | 41,82 % | 39/43 |

Sur VAL10, les 11 rattachements corrects d'origine sont tous conservés.
Cinq rattachements corrects supplémentaires sont mesurés parmi douze
nouveaux cas évaluables. Le taux passe de 68,75 % à 57,14 %. La précision
des pièces passe de 100 % à 94,29 % dans le replay à polygones fixes.
La précision des fenêtres reste à 100 %. Le taux de plans cohérents reste
à 0/10 et 0/12. Des bandes corroborées améliorent le F1 mur sur les deux
lots. Elles peuvent aussi ajouter des murs isolés et restent expérimentales.

Le passage de 512 à 640 px sur VAL10 fait passer le mIoU régions de
41,02 % à 50,38 %, le mIoU symboles de 29,17 % à 37,95 %, le F1 portes
de 39,66 % à 52,03 % et le F1 jonctions de 32,37 % à 39,11 %.
La médiane d'inférence CPU observée passe de 1,54 s à 1,81 s.
La précision des fenêtres reconstruites passe de 100 % à 80 %, et le
plan coté reste bloqué à la topologie. La résolution d'import reste
à 512 px. Les résultats justifient de mesurer la résolution sur un lot
plus large avant de modifier les poids.

Sur VAL12, le mIoU régions passe de 55,57 % à 56,52 %, le mIoU symboles
de 46,60 % à 49,82 % et le F1 jonctions de 60,75 % à 63,86 %. La
médiane CPU passe de 1,65 s à 2,07 s. Le nouveau rappel des murs et
des pièces s'accompagne de deux rattachements exacts en moins et
d'une précision fenêtres de 79,31 %. Aucun des douze plans ne franchit
la topologie. Le décodeur amont a aussi émis un avertissement de
division par zéro pour une surface de baie dégénérée à 640 px.

Dans VAL12, de quatre plans par style, les comptages d'objets appariés
sont les suivants pour la topologie précédente et la topologie révisée.

| Style | Murs | Pièces | Portes | Fenêtres |
| --- | ---: | ---: | ---: | ---: |
| `colorful` | 34 → 34 | 7 → 10 | 3 → 8 | 2 → 3 |
| `high_quality` | 45 → 45 | 12 → 16 | 4 → 9 | 8 → 10 |
| `high_quality_architectural` | 37 → 37 | 10 → 11 | 3 → 3 | 8 → 10 |

## Diagnostic des plans VAL10

Les constats ci-dessous recoupent le raster, les objets SVG et les
détections exportées. Le fichier de revue distingue le périmètre
géométrique des défauts de reconstruction. La calibration de `5748`
provient de la cote imprimée 4 800 mm et de deux points pris sur les
extrémités de cette cote dans le raster. Elle sert à tenter la conversion
et ne permet pas d'estimer une erreur indépendante en mètres.

| Plan | Constat principal |
| --- | --- |
| 333 | L'entrée annotée est concave. Les zones rectangulaires retrouvées ont permis de conserver une porte et une fenêtre supplémentaires. Des connexions restent ambiguës. |
| 1654 | L'entrée contourne les cloisons et le décodeur fusionne les régions. Aucun parent avec deux côtés intérieurs fiables pour les portes concernées. |
| 5559 | Plusieurs niveaux sont visibles. Les cloisons fragmentées et les jonctions incomplètes laissent des segments isolés. |
| 3015 | Deux vues de niveau distinctes, et deux enveloppes sans liaison justifiée. |
| 5748 | Plan retenu dans le périmètre pour son logement orthogonal. Le séjour accepte une coupe rectangulaire faible. Baseline puis replay · 6 → 11 pièces appariées, 1 → 4 portes, 5 → 9 fenêtres. Une région fusionnée, un trait de carport isolé et une porte sans pièces démontrées bloquent le JSON. |
| 6244 | Entrée ramifiée qui recouvre les réserves dans sa boîte englobante. Quelques pièces supplémentaires sont récupérées, mais le graphe d'accès reste incomplet. |
| 7842 | Le séjour central s'enroule autour de rangements. Les murs et baies existent dans les détections, mais certains contours de pièces ne peuvent pas devenir des rectangles indépendants. |
| 555 | Entrée courbe et dégagement ramifié. Plusieurs pièces et extrémités de murs ne sont pas vectorisées de façon exploitable. |
| 9885 | Quatre vues disjointes dans l'image et un second raster d'étage. Un plan de niveau unique ne peut pas être établi automatiquement. |
| 6136 | Entrée à décrochements et garage attenant. L'extraction contient un contour invalide, des pièces fusionnées et plusieurs baies non rattachées. |

Les trois dessins externes du dossier de démo ont été repassés au
checkpoint officiel. Le dessin du Metropolitan Museum a fourni 21
polygones muraux, 10 portes et 3 fenêtres au décodeur. L'enveloppe et
l'association aux pièces restent invalides. Les deux autres images
n'ont fourni aucun contour exploitable. La démo contrôlée reste le cas
qui passe de l'image à la maquette 3D.

## Rejouer et conserver les résultats

```powershell
.venv-cv/Scripts/python scripts/cubicasa_subset.py .local-review/experiments/dataset --cohort .local-review/experiments/colab-baseline/sample.json
.venv-cv/Scripts/python -m plan_import.benchmark .local-review/experiments/dataset --split val --limit 10 --stage architecture --replay .local-review/experiments/colab-baseline --reviews docs/cubicasa-val10-scope.json --output .local-review/experiments/replay-refined
.venv-cv/Scripts/python scripts/cubicasa_subset.py .local-review/experiments/dataset --selection docs/cubicasa-val12-selection.json
.venv-cv/Scripts/python -m plan_import.benchmark .local-review/experiments/dataset --split val --selection docs/cubicasa-val12-selection.json --stage both --prediction-cache .local-review/experiments/raw-predictions --output .local-review/experiments/val12-refined
```

Ajouter `--recover-wall-strips` pour évaluer séparément la récupération
expérimentale. Utiliser des dossiers de résultats distincts. Le replay
produit `comparison.json`. Les rapports indiquent le commit ArchiGen, la
présence de changements locaux, la configuration, les dénominateurs et
les strates par style et nombre de pièces annotées. Le cache raw est
indexé par le raster, les poids, la révision amont, la résolution, la
version PyTorch et le périphérique. La lecture interdit pickle. Si le
prétraitement change, incrémenter sa version dans la clé de cache.

Pour comparer les résolutions sur le même lot, définir
`ARCHIGEN_CV_RESOLUTION=640` et relancer le benchmark avec les mêmes
identifiants, le prédicteur mis en cache et un dossier de sortie distinct.
Dans Colab, conserver l'environnement Python 3.12. Le notebook réessaie
la création du venv après installation de `python3.12-venv` si ensurepip
manque et si le runtime permet cette installation.
