# Importer un plan architectural par vision

Le module mesure les murs et les baies d’un dessin PNG ou JPEG orthogonal
avec OpenCV. Il reconstruit les surfaces intérieures à partir des murs et
utilise CubiCasa5K en repli pour les dessins où les indices sont insuffisants.
Le tracé manuel sur l’image fonctionne aussi à partir d’un brouillon vide. Le contrat
`Plan` existant reste la sortie. FastAPI transmet le résultat valide aux vues
SVG et Three.js V2 par le même parcours que les autres plans. Le planificateur,
Ollama et le calcul thermique sont indépendants de l'import.

## Importer et vérifier

Importez le dessin, lancez l’analyse, puis comparez les murs et les baies
superposés à l’image. Corrigez les éléments manquants ou décalés si nécessaire.
Cliquez aux deux extrémités d’une cote imprimée, entrez la longueur en mètres,
puis relancez l’import. Le JSON métrique est téléchargeable après validation.

Si le contour est difficile à lire, le menu **Lecture du dessin** permet
de choisir CubiCasa ou **Tracer sur l’image à partir de zéro**. Dans ce dernier
cas, tracez les bandes de murs par deux coins opposés, vérifiez le contour,
puis placez les portes et fenêtres. Les pièces sont calculées à partir des murs.
Les zones de sol rectangulaires peuvent découper un espace continu sans
ajouter une cloison.

Les clients historiques qui envoient uniquement `known_dimension_m` en
mode automatique utilisent l’importeur `plan_import.legacy`. Celui-ci
interprète la valeur comme la largeur extérieure du bâtiment et vise des
dessins simplifiés. Les clients utilisant les deux points de cote suivent
le même parcours que l’éditeur.

Le plan affiche un seul libellé et compte une seule fois chaque espace
physique. Sur Windows, la reconnaissance locale des textes lit les noms
imprimés sur le dessin lorsque la langue est disponible. Elle utilise
l’anglais par défaut. Définissez `ARCHIGEN_OCR_LANGUAGE=fr-FR` pour un
dessin en français avec la langue installée. Les espaces sans texte
reconnu restent sans nom. Après validation, ouvrez **Nommer les espaces**
pour compléter ou corriger les noms et télécharger le JSON mis à jour.

## Environnement CPU local

Depuis la racine, préparez l’application et les ressources Three.js avec les
[instructions principales](../README.md#installation-et-validation).
Créez ensuite l’environnement Python 3.12 de l’import. Cette première étape
active OpenCV et le tracé manuel.

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m venv .venv-cv
.\.venv-cv\Scripts\python.exe -m pip install -r plan_import/requirements-cv.txt
```

**Linux**

```sh
.venv/bin/python -m venv .venv-cv
.venv-cv/bin/python -m pip install -r plan_import/requirements-cv.txt
```

Lancez FastAPI depuis l’environnement applicatif `.venv`. Le serveur
démarre le worker `.venv-cv` au premier import. Dans l’onglet **Plan**,
le menu **Lecture du dessin** propose **Suivre les traits du dessin** pour
utiliser OpenCV directement.

### Repli facultatif CubiCasa5K

Installez PyTorch CPU, puis téléchargez les sources épinglées et les poids
officiels dans `.local-review/`. Les données de formation ou d’évaluation
ne sont pas requises pour l’import.

**Windows PowerShell**

```powershell
.\.venv-cv\Scripts\python.exe -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv-cv\Scripts\python.exe -m pip install gdown==5.2.0
New-Item -ItemType Directory -Force .local-review | Out-Null
git clone https://github.com/CubiCasa/CubiCasa5k.git .local-review/cubicasa5k
git -C .local-review/cubicasa5k checkout --detach c34440266665a11f4484eb06cd2e4b7d72ad76c1
.\.venv-cv\Scripts\gdown.exe 1gRB7ez1e4H7a9Y09lLqRuna0luZO5VRK -O .local-review/model_best_val_loss_var.pkl
Get-FileHash .local-review/model_best_val_loss_var.pkl -Algorithm SHA256
```

**Linux**

```sh
.venv-cv/bin/python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
.venv-cv/bin/python -m pip install gdown==5.2.0
mkdir -p .local-review
git clone https://github.com/CubiCasa/CubiCasa5k.git .local-review/cubicasa5k
git -C .local-review/cubicasa5k checkout --detach c34440266665a11f4484eb06cd2e4b7d72ad76c1
.venv-cv/bin/gdown 1gRB7ez1e4H7a9Y09lLqRuna0luZO5VRK -O .local-review/model_best_val_loss_var.pkl
sha256sum .local-review/model_best_val_loss_var.pkl
```

Le fichier de la [page officielle des poids](https://drive.google.com/file/d/1gRB7ez1e4H7a9Y09lLqRuna0luZO5VRK/view)
faisait 208 651 193 octets lors de la vérification. Le SHA-256 observé localement
est `dd20b4e1bf1d670f2125107b079df06958b1ccd36e49a464ab739aeb00b8e7a2`.
Ce sont les octets récupérés de cette page. Aucune somme signée par l'éditeur
n'a été identifiée. Le worker vérifie ce digest et charge uniquement les poids
avec `weights_only=True`, puis applique strictement `model_state`. La
révision du dépôt amont doit correspondre et les fichiers suivis doivent
rester intacts. Le code amont conserve sa licence CC BY-NC 4.0. Le dépôt
Zenodo déclare CC BY-NC-SA 4.0 pour les données. Une licence distincte des
poids reste à confirmer avant toute redistribution. [Code officiel](https://github.com/CubiCasa/CubiCasa5k/blob/c34440266665a11f4484eb06cd2e4b7d72ad76c1/LICENSE) · [Données](https://zenodo.org/records/2613548)

Le worker cherche les chemins ci-dessus par défaut. `ARCHIGEN_CV_PYTHON`,
`ARCHIGEN_CV_SOURCE` et `ARCHIGEN_CV_WEIGHTS` permettent une installation
ailleurs. `ARCHIGEN_CV_SHA256` permet d'épingler explicitement un autre
fichier vérifié. `ARCHIGEN_CV_DEVICE` vaut `cpu` par défaut. La valeur par
défaut `ARCHIGEN_CV_RESOLUTION=auto` essaie 512, 640 puis 768 px, avec arrêt
anticipé lorsqu'une topologie cohérente est suffisamment étayée. La sélection
utilise les murs, la couverture des pièces, l'attachement des baies et les
confiances du modèle. L'analyse indique sa résolution et les passes tentées.
Une valeur entière de 128 à 768 fixe une seule résolution pour un essai.

## Démonstration et vérification

L’exemple suivant vérifie le parcours avec le repli CubiCasa5K installé.

```powershell
.venv-cv/Scripts/python scripts/draw_cv_demo.py .local-review/cv-drawn-plan.png
node scripts/prepare-viewer.mjs
.venv/Scripts/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Dans **Importer un plan**, choisir l'image et lancer une analyse en pixels.
La superposition montre les sorties du réseau et du décodeur officiel.
Sélectionner les extrémités du segment de cote (100,80) et (740,80), saisir
8 m et relancer l'import. Le worker réutilise l'analyse de la même image.
Cette image est un dessin architectural original et coté utilisé comme cas
de démonstration. Le réseau traite ses pixels. Son résultat doit être
distingué des tests unitaires qui fournissent des polygones eux-mêmes.

Le test navigateur réel reproduit ces actions et crée cinq vues locales.

```powershell
node tests/browser/import.mjs .local-review/cv-drawn-plan.png 100 80 740 80 8
node tests/browser/viewer.mjs
.venv/Scripts/python -m pytest -q
node --test tests/js/*.test.js
```

`ARCHIGEN_URL` sélectionne le port. `BROWSER_CHANNEL` et
`BROWSER_EXECUTABLE` suivent la convention des tests du visualiseur.
Les autres tests de CV utilisent des polygones contrôlés et ne demandent pas
les poids. Le test de décodage nécessite Pillow. Installer pytest dans
`.venv-cv`, puis lancer
`.venv-cv/Scripts/python -m pytest --noconftest -p no:cacheprovider -q tests/test_cv_preprocess.py`.

## Inference, topologie et calibrage

- **Entrée.** La route accepte 15 Mio et le décodeur 16 mégapixels. Pillow valide
  le format et applique EXIF. L'adaptateur compose sur fond blanc, préserve les
  proportions, complète par padding, normalise RVB dans [−1, 1] et inverse le
  redimensionnement. Le seul passage réseau traite un lot de taille un. Les
  sorties sont 21 cartes de jonctions, 12 classes de régions et 11 de symboles.
- **Adaptations amont.** La définition hourglass de la révision épinglée est
  chargée sans l'import du modèle de pose utilisé pour l'initialisation
  d'entraînement. `get_polygons` est réutilisé sur les probabilités officielles.
  L'appel à `scipy.stats.mode` conserve une dimension pour reproduire l'API
  historique. Les collections Shapely sont parcourues pour retenir les contours
  polygonaux. Les scores sont des moyennes des probabilités régionales, pas des
  probabilités d'exactitude architecturale.
- **Géométrie.** Les coupes dans les bandes donnent l'axe et l'épaisseur.
  Les doublons et fragments cohérents sont fusionnés. Au droit d'une
  interruption, une jonction ou une baie doit soutenir la réparation.
  Les murs aux intersections sont raccordés et nodés pour polygoniser
  l'enveloppe. Les cellules fermées peuvent séparer deux pièces fusionnées
  par le décodeur. Les rectangles se calent sur les parements des mêmes murs.
  Les critères initiaux de rectangulation sont IoU ≥ 0,72 et fractions
  d'aire ajoutée et perdue ≤ 0,22. Ces seuils restent à évaluer sur validation.
- **Baies.** La distance normale, l'orientation et le recouvrement déterminent
  un parent unique. La projection des bords donne la largeur et l'offset
  depuis le premier point de l'axe. Inverser un mur implique
  `nouvel_offset = longueur − ancien_offset − largeur`. Une baie en conflit
  empêche l'import automatique. Le graphe d'accès ne traverse pas les fenêtres.
- **Calibration.** Les points sont dans le raster original orienté EXIF,
  en coordonnées continues mesurées depuis les bords. Le facteur
  `s = distance_m / hypot(dx_px, dy_px)` convertit les mesures.
  `x = u × s`, `y = (H − v) × s`. Les indices de prédiction sont ramenés
  aux centres avant l'inversion du prétraitement. Three.js reçoit
  `(x, hauteur, −y)`. Les clics et la cote sont conservés dans
  `scale_provenance`. Une seule cote suppose une image rectifiée à échelle uniforme.
- **Sortie.** La géométrie passe Pydantic et `validate_geometry(completed=True)`.
  La hauteur des murs, les hauteurs et allèges de baie, et le nord restent
  des hypothèses documentées. Le site, les matériaux et le paysage ne sont
  pas extraits. Le visualiseur peut produire sa présentation illustrative.

`POST /api/plan/import` accepte `image`, `known_dimension_m` et,
ensemble, `x1`, `y1`, `x2`, `y2`. Le succès conserve
`{plan, seconds, warnings?}` et ajoute `analysis` et `review` pour le
parcours interactif. Une analyse sans publication renvoie
`{status, analysis, review, seconds}` et conserve le plan précédemment validé.
Les états sont `calibration_required`,
`invalid_calibration` et `unsupported_geometry`. Un producteur externe
historique conserve sa signature (image, longueur). La vérification de santé
statue sur la configuration du worker sans charger le réseau.

Le premier profil vise les plans résidentiels orthogonaux, d'un niveau, avec
pièces représentables en rectangles. Une enveloppe ouverte ou détachée,
une pièce irrégulière, une mauvaise photo ou une baie orpheline peut justifier
un refus. La qualité et la portée des détections s'apprécient sur l'aperçu.
Un échec de publication conserve les polygones disponibles.

## Colab, import hors ligne et évaluation

Ouvrir [le notebook](../docs/cubicasa_colab.ipynb) dans Colab avec Python 3.12.
Créer une archive du code avec `git archive --format=zip -o .local-review/archigen-cv.zip HEAD`.
Le notebook installe un environnement séparé, détecte CUDA, vérifie les poids
et télécharge l'archive officielle sur Colab. Le premier essai prépare les
10 premières entrées de `val.txt`, en conservant les listes officielles.
Choisir `network`, `architecture` ou `both`. Le rapport distingue la
segmentation et les jonctions brutes, l'extraction des polygones et la reconstruction.
Les résultats du modèle n'entrent pas dans la revue de compatibilité.
Compléter le fichier de revue fourni dans le ZIP à partir des images et
des annotations. Renseigner une calibration uniquement lorsqu'elle a été
vérifiée indépendamment. Les plans sans cote contribuent aux métriques
en pixels. Le rapport quantifie la couverture de la conversion métrique.

Le banc s'exécute aussi avec les dépendances de
`plan_import/requirements-evaluation.txt` et
`python -m plan_import.benchmark DATASET --split val --limit 10 --output RESULTS`.
`DATASET` est le dossier contenant les trois listes officielles et les dossiers
d'échantillons. `--reviews` prend le manifeste de revue. L'appariement de baies
aux murs est évalué sur les associations attestées dans le SVG. Les sorties
comprennent les dénominateurs, le rapport par plan et des fichiers de diagnostic.
`--adaptive-replay RAPPORT_512 RAPPORT_640 RAPPORT_768 --stage architecture`
réutilise les polygones de trois rapports à cohorte identique. La sélection
est déjà terminée lorsque le banc lit les SVG pour calculer les scores.

Pour une seule image, la CLI produit les résultats pixel hors ligne.

```powershell
.venv-cv/Scripts/python -m plan_import.inference IMAGE --output .local-review/analysis.json
.venv/Scripts/python -m plan_import.conversion .local-review/analysis.json --image IMAGE --points X1 Y1 X2 Y2 --metres DISTANCE --output .local-review/imported-plan.json
```

La CLI vérifie que le fichier d'analyse correspond à l'image par SHA-256. Le
plan résultant peut être collé dans **Valider / afficher**.

`python -m plan_import.evaluate manifest.json --iou 0.5 --output report.json`
compare des analyses et références annotées. Le manifeste est une liste
d'objets avec `analysis` et `truth` (chemins relatifs au manifeste),
éventuellement `calibration` (objet `start`, `end`, `distance_m`),
`metric_truth` (Plan indépendant avec les mêmes IDs vérifiés) et
`viewer_ready` (observation d'un essai navigateur). Les annotations
`truth` contiennent `image_sha256` et `detections` au format de
`analysis.py`, transcrites depuis des annotations vérifiées dans le même
repère pixel. Le rapport sépare segmentation, détection, classification
des pièces appariées, erreurs métriques et taux de plans validés. Ajuster
les seuils sur la validation, geler le protocole, puis mesurer le lot test.
Aucun entraînement ni parcours du corpus complet n'est requis pour la démo.
