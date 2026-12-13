# Reconstruction de plans réels

La contribution reconstruit le plan CubiCasa5K `high_quality_architectural/2148` à partir de son image originale à 640 px. La cote imprimée de 5,15 m donne un JSON métrique conforme. Un deuxième import métrique réussit sur le plan de finitions du prototype résidentiel de 400 pi² de la ville de Carpinteria, après rotation de 90°. Les deux imports ont été ouverts dans les vues 2D et Three.js existantes.

## Cohorte et échelle

Le script `scripts/cubicasa_subset.py` récupère les SVG par plages d’octets depuis l’[archive officielle CubiCasa5K](https://doi.org/10.5281/zenodo.2613548). La partition `val.txt` impose l’appartenance des plans. Le criblage `plan_import.cohort` travaille sur les annotations avant toute prédiction. Il examine le nombre de niveaux, le remplissage des rectangles, les recouvrements entre pièces, les bandes de murs et la connexité des régions intérieures. Les signaux servent à présélectionner les dessins pour la revue, sans décider à eux seuls de leur compatibilité.

Sur 199 SVG disponibles, 26 ont été présélectionnés et revus avec leurs rasters. La cohorte retient 20 logements de plain-pied couvrant trois styles, de 3 à 15 espaces intérieurs annotés. Les plans écartés à la revue présentaient notamment une annotation manuscrite qui modifiait le volume, des volumes distincts, un recadrage insuffisant de l’unité ou un espace impossible à réduire à une zone rectangulaire sans pertes importantes. Les listes `cubicasa-compatible-val20.json` et `cubicasa-compatible-val20-reviews.json` fixent les identifiants, les motifs de compatibilité et les quatre cotes vérifiées. Une aire d’annonce ou une échelle graphique dont l’unité est illisible ne donne pas de référence métrique à l’importeur.

## Expériences CPU appariées

Les mêmes 20 images `F1_scaled.png` et le même checkpoint officiel sont utilisés pour chaque taille. La référence de code est `bebfe9a`. Les sorties brutes du réseau sont mises en cache par image, checkpoint, appareil et résolution. La topologie de référence est rejouée sur les polygones extraits avec le décodeur de référence. Le décodage final retire uniquement les contours de baie exactement identiques, puis la topologie finale est rejouée sur ces prédictions. La segmentation reste identique avant et après à résolution fixée.

| Résolution | mIoU régions | mIoU icônes | Temps réseau médian | Topologies valides avant → après | JSON métriques avant → après |
|---:|---:|---:|---:|---:|---:|
| 512 | 56,0 % | 51,2 % | 1,45 s | 0/20 → 3/20 | 0/4 → 0/4 |
| 640 | 59,4 % | 57,9 % | 2,18 s | 0/20 → 2/20 | 0/4 → 1/4 |
| 768 | 61,1 % | 61,1 % | 3,76 s | 0/20 → 0/20 | 0/4 → 0/4 |

Les temps réseau proviennent des passes d’inférence d’origine, conservés dans le cache. Le pic du jeu de travail Windows a aussi été mesuré lors d’un passage neuf par résolution sur le même plan 6320, en incluant chargement et décodage. Les valeurs mesurées étaient de 627, 775 et 1 245 Mio. Ce relevé par processus est indicatif et dépend de la charge de la machine. La topologie finale seule a pris une médiane d’environ 0,11 à 0,13 s par plan dans le rejeu.

Rappel des objets reconstruits à IoU ≥ 0,50, avec appariement un-à-un aux objets SVG.

| Résolution | Pièces avant → après | Murs avant → après | Portes avant → après | Fenêtres avant → après | Mur parent correct avant → après |
|---:|---:|---:|---:|---:|---:|
| 512 | 46,0 → 56,9 % | 56,9 → 59,9 % | 31,2 → 35,2 % | 51,5 → 52,4 % | 76/93 → 82/99 |
| 640 | 55,5 → 62,8 % | 62,2 → 63,2 % | 33,6 → 43,8 % | 47,6 → 59,2 % | 82/92 → 105/117 |
| 768 | 43,1 → 51,1 % | 62,2 → 63,8 % | 22,7 → 28,9 % | 34,0 → 35,0 % | 59/64 → 62/73 |

Le dénominateur d’attachement compte les baies appariées dont le mur parent SVG est connu. La précision des murs à 640 px passe de 64,7 à 61,3 %, en partie parce que le découpage aux transitions façade/cloison crée des segments supplémentaires. Une topologie cohérente peut aussi manquer un objet ou compter deux segments pour une même fenêtre. Ces limites apparaissent dans les scores et les vues superposées.

## Diagnostic de la reconstruction

L’expérience oracle `plan_import.oracle` envoie les polygones et jonctions de référence au même reconstructeur, avec une provenance `diagnostic-svg-oracle`. Cette voie de diagnostic ne transmet aucun élément SVG au décodage ou à l’import de production et n’exporte pas de plan canonique utilisateur. Elle passe de 7/20 à 10/20 topologies cohérentes et de 2/4 à 3/4 validations géométriques sur les plans étalonnables. Les cas où l’oracle échoue désignent encore des limites du reconstructeur ou du contrat. Les cas où l’oracle réussit mais où l’image échoue permettent de cibler la prédiction et la vectorisation.

La reconstruction sépare les régions fusionnées lorsque plusieurs cellules libres sont appuyées par des bandes de murs observées. Elle conserve l’intersection de chaque cellule avec la prédiction et vérifie les autres régions qui la revendiquent. Elle retire la surface occupée par les murs du calcul d’ajustement des pièces, ancre les limites de zones ouvertes aux contours observés et prend en compte les baies dans le choix de la face adjacente. Une projection extérieure peut être exclue seulement avec un raccord voisin étayé ou une évidence extérieure positive sans conflit intérieur. La validation géométrique partagée conserve les mêmes contraintes.

Le cas 5748 reste séparé du score de la cohorte. L’image et le SVG montrent une porte et son pan de mur en diagonale au nord-ouest. La cote imprimée de 4,80 m reste documentée. À 512 px, la région irrégulière, le segment isolé du carport et l’attachement non résolu restent des erreurs. À 768 px, le rejeu sur les mêmes prédictions réduit les conflits de pièces de deux à un et les attachements non résolus de sept à trois. Le logement complet demeure hors du contrat orthogonal actuel.

## Exemples et contrôle navigateur

- **2148 à 640 px.** Les quatre pièces et les quatre portes annotées sont appariées. Sept fenêtres sur sept sont appariées, avec une prédiction de fenêtre supplémentaire. Le JSON comporte 4 pièces, 10 segments de murs et 12 baies. Le contour principal, les divisions et les ouvertures correspondent au dessin. Le poêle et les petits retraits sont approximés par les bandes détectées, visibles en 3D. Le validateur émet un avertissement d’accès extérieur pour deux zones dont la connexion ouverte n’est pas représentée dans son graphe de portes.
- **6320, 13812 et 14887.** Trois autres images officielles passent les contrôles de topologie. 6320 récupère cinq pièces sur cinq, 13812 six sur six et 14887 cinq sur six. Aucune cote linéaire vérifiée n’a été retenue pour ces trois images.
- **Carpinteria, prototype 400 pi².** L’image provient de la vue « Plan 1 – Finish Plan » de la feuille A1-101 du [dossier publié par la ville](https://carpinteriaca.gov/city-hall/community-development/planning/accessory-dwelling-unit-program/preapproved-adus/). Rendu de la page PDF 8 à 144 ppp, recadrage `(1766, 381, 2751, 1248)`, puis rotation de 90° dans le sens antihoraire. L’échelle indiquée `¼″ = 1′` correspond à 720 px pour 20 pieds à cette résolution, contrôlés par la cote du même bâtiment sur la feuille. Les points `(100, 940)` et `(100, 220)` donnent 6,096 m dans l’image orientée. L’import restitue 3 pièces, 10 segments et 10 baies. La distribution principale correspond au plan, avec une petite projection de mur parasite et des menuiseries approximées.
- **Autres essais externes.** Le plan de [Habitat for Humanity à Missoula](https://www.habitat.org/sites/default/files/2-Missoula-Montana.pdf) et le prototype 480 pi² du [rapport public de Carpinteria](https://carpinteriaca.gov/wp-content/uploads/2022/09/9-26-2022_Agenda_Item_No._15_-_Staff_Report_.pdf#page=11) restent bloqués par la récupération de pièces ou l’attachement de baies. Le [plan 21271DR](https://www.architecturaldesigns.com/house-plans/simple-2-bedroom-house-plan-21271dr) a également été testé, avec des cloisons obliques et un escalier visibles.

`tests/browser/import.mjs` a traversé l’inférence, le choix de la cote, l’export JSON, les vues 2D et Three.js, puis la vérification de préservation du résultat lors d’un envoi invalide. Les captures et sorties se trouvent dans `.local-review/experiments/viewers-2148`, `.local-review/experiments/viewers-carpinteria` et `.local-review/experiments/deliverable-val20-*`. Elles restent locales. La hauteur, les allèges et l’orientation géographique gardent les valeurs supposées de l’importeur.

## Reproduction

```powershell
$e = '.local-review/experiments'
$cv = '.\.venv-cv\Scripts\python.exe'
& $cv scripts/cubicasa_subset.py "$e/dataset" --selection docs/cubicasa-compatible-val20.json
& $cv -m plan_import.cohort "$e/dataset" --output "$e/cohort-screen"
& $cv -m plan_import.oracle "$e/dataset" --selection docs/cubicasa-compatible-val20.json --reviews docs/cubicasa-compatible-val20-reviews.json --output "$e/oracle"
foreach ($resolution in 512, 640, 768) {
  $env:ARCHIGEN_CV_RESOLUTION = "$resolution"
  & $cv -m plan_import.benchmark "$e/dataset" --selection docs/cubicasa-compatible-val20.json --reviews docs/cubicasa-compatible-val20-reviews.json --prediction-cache "$e/raw-predictions" --artifacts 20 --output "$e/validation-$resolution"
}
```

Le traitement a été fait sur CPU. L’onglet Colab existant a été rouvert et aucun calcul GPU ni entraînement n’a été nécessaire. La priorité reste la fermeture des enveloppes, la distinction entre équipements et cloisons, ainsi que la couverture des baies réelles. Les résultats ne justifient pas encore un entraînement coûteux sur la base de la seule précision de segmentation.
