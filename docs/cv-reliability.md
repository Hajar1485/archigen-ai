# Fiabilité de la reconstruction CV

L’import adaptatif valide la topologie de 4 des 20 plans CubiCasa5K et convertit 1 des 4 plans dotés d’une cote certaine. Le rejeu SVG valide 19 topologies sur 20, contre 10 avant les corrections. Une nouvelle reconstruction métrique a été vérifiée dans les vues 2D et Three.js sur le plan de 480 pi² de Carpinteria.

## Comparaison appariée

Les 20 images et leurs quatre références métriques sont fixées dans `cubicasa-compatible-val20.json` et `cubicasa-compatible-val20-reviews.json`. La référence d’implémentation est `8183997`. Les trois résolutions ont été évaluées avec les tenseurs CPU du même checkpoint et des mêmes rasters `F1_scaled.png`. Le tableau compare les objets reconstruits aux annotations par appariement unique à IoU ≥ 0,50. Une topologie valide peut encore manquer des objets visibles.

| Configuration | Topologie | JSON métrique | Pièces P/R | Murs P/R | Portes P/R | Fenêtres P/R | Mur parent correct |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Référence 512 | 3/20 | 0/4 | 89,7 / 56,9 | 60,9 / 59,9 | 83,3 / 35,2 | 90,0 / 52,4 | 82/99 |
| Référence 640 | 2/20 | 1/4 | 96,6 / 62,8 | 61,3 / 63,2 | 96,6 / 43,8 | 88,4 / 59,2 | 105/117 |
| Référence 768 | 0/20 | 0/4 | 92,1 / 51,1 | 55,4 / 63,8 | 94,9 / 28,9 | 85,7 / 35,0 | 62/73 |
| Corrigé 512 | 3/20 | 0/4 | 88,9 / 58,4 | 61,7 / 59,9 | 83,9 / 36,7 | 93,7 / 57,3 | 89/106 |
| Corrigé 640 | 3/20 | 1/4 | 94,6 / 63,5 | 62,3 / 63,5 | 96,7 / 46,1 | 92,9 / 63,1 | 112/124 |
| Corrigé 768 | 1/20 | 0/4 | 92,2 / 51,8 | 55,6 / 63,8 | 90,7 / 30,5 | 87,8 / 35,0 | 63/75 |
| Adaptatif | 4/20 | 1/4 | 89,9 / 71,5 | 61,3 / 63,2 | 86,5 / 50,0 | 93,4 / 68,9 | 117/135 |

P et R sont la précision et le rappel en pourcentage. Le dénominateur d’attachement compte les ouvertures appariées pour lesquelles le SVG donne un mur parent. L’adaptatif récupère plus de baies et augmente le nombre d’attachements corrects. Sa précision des portes est inférieure à celle du mode fixe 640. Les quatre réussites sont 6320, 2148, 13812 et 14887, soit les mêmes quatre plans distincts qui réussissaient sur l’ensemble des trois résolutions de référence. Le taux de conversion métrique de la cohorte demeure donc à 1/4.

## Sélection, temps et mémoire

Le worker essaie 512, 640 et 768 px et s’arrête lorsqu’une topologie cohérente possède une couverture, un attachement et une confiance suffisants. Une topologie valide est prioritaire. Les fractions d’occupation et de couverture sont calculées dans le repère de l’image à partir des détections du candidat. Un contour de baie rejeté augmente l’incertitude utilisée par la sélection. Les trois rapports fixes sont lus et la sélection est terminée avant la lecture des SVG pour les scores. Le réglage à résolution fixe reste disponible.

Dans le rejeu adaptatif, 7 plans choisissent 512, 9 choisissent 640 et 4 choisissent 768. Trois plans s’arrêtent dès la première passe et 17 utilisent les trois résolutions. La médiane du temps réseau cumulé est de 7,21 s, contre 1,45 s à 512, 2,18 s à 640 et 3,76 s à 768. Ces valeurs proviennent des temps des passes CPU conservés avec les prédictions. La médiane du décodage et de la sélection est de 5,47 s en adaptatif, contre 1,44, 1,45 et 2,58 s en résolution fixe. Les rejeux utilisent des mesures collectées à différentes charges CPU.

Sur le même plan 6320, les pics de mémoire de processus Windows de la campagne de référence étaient de 627, 775 et 1 245 Mio, chargement et décodage compris. Une exécution neuve adaptative prend 2,02 s d’inférence et 671 Mio, avec arrêt à 512 px. L’import navigateur du nouveau plan Carpinteria à trois passes affiche un pic de 960 Mio. Ces deux mesures adaptatives illustrent les deux parcours et ne constituent pas une moyenne mémoire sur la cohorte.

## Filtrage et topologie

Le premier filtre a supprimé deux vraies portes appariées. Le seuil final tient compte du faible signal dense fréquent au milieu d’une porte. Sur les 60 couples image/résolution, le filtre final retire 16 propositions de fenêtre et 3 de porte sans perdre d’objet précédemment apparié à IoU ≥ 0,50. Cette vérification compare les mêmes prédictions avant et après le filtre. Le grand faux vitrage de 2148 disparaît et ses 4 portes et 7 fenêtres annotées restent appariées.

Les murs sans surface et les bandes de pièce confinées à un mur sont signalés. Une surépaisseur vectorisée peut être réduite lorsque les deux bandes voisines sont alignées, qu’un noyau continu est visible dans le masque dense et qu’un épaulement manque de soutien. Sur le plan Carpinteria de 400 pi², la saillie extérieure disparaît. L’import actualisé conserve ses trois pièces et dix baies, et passe de dix à huit segments de mur.

Le diagnostic SVG passe de 10/20 à 19/20 topologies et de 3/4 à 4/4 conversions métriques de diagnostic. Les cas 1611, 14599 et 14927 sont résolus avec des corrections génériques.

- **1611** conserve la jonction entre des bandes de façade d’épaisseurs différentes qui partagent la même face. Le trait de cloison atteint les deux axes et la cuisine est rattachée à l’enveloppe fermée.
- **14599** permet d’ajuster une pièce longue à un retrait court lorsque le contour et la face d’un mur confirment le même retrait.
- **14927** conserve le passage ouvert entre les zones adjacentes. Deux murs encadrent la zone et les contours observés des zones voisines corroborent ses deux extrémités libres.
- **8079** conserve une porte sans attachement intérieur complet. La chambre et la salle d’eau se rejoignent sur une limite à décrochement. Les rectangles ajustés ne permettent pas de rattacher intégralement la baie aux deux pièces avec les contraintes actuelles.

## Imports et vérification visuelle

| Exemple | Résultat navigateur |
|---|---|
| CubiCasa5K 2148 | 4 pièces, 10 segments, 11 baies. La cote de 5,15 m et les deux vues sont vérifiées. Un avertissement d’accès demeure pour deux zones. |
| Carpinteria 400 pi² | 3 pièces, 8 segments, 10 baies. Les deux vues montrent la façade sans la surépaisseur parasite qui dépassait vers l’extérieur. |
| Carpinteria 480 pi² | **Nouvel import**, 4 pièces, 10 segments, 9 baies. JSON métrique conforme et contrôles 2D et Three.js réussis. La distribution générale correspond au dessin. Le graphe conserve un avertissement d’accès extérieur pour trois zones. |
| Démonstration contrôlée | 2 pièces, 5 segments, 4 baies. Le passage par le navigateur utilise le segment de 8 m du dessin. |
| Studio de Sacramento | La vue de plan A2.1 a été essayée sur l’image d’origine et après rotation. L’ajustement de pièces et l’attachement des baies bloquent la conversion. |

Le nouvel exemple Carpinteria provient de la vue « Plan 2 – Floor Plan » sur la page PDF 8 de la feuille A2-101. Rendu à 144 ppp, recadrage `(281, 1733, 1563, 3236)`, puis rotation antihoraire de 90°. La cote imprimée de 16 pieds donne 4,8768 m entre `(110, 971)` et `(110, 395)` dans le raster orienté. [Plans officiels de Carpinteria](https://carpinteriaca.gov/city-hall/community-development/planning/accessory-dwelling-unit-program/preapproved-adus/) · [Plan officiel de Sacramento](https://adu.cityofsacramento.org/content/dam/cityofsacramento/adu/plan/ADU_STUDIO.pdf)

Les rapports et images sont conservés sous `.local-review/experiments`. Les sous-dossiers `reliability-measured-adaptive`, `reliability-v2-oracle`, `reliability-viewer-carpinteria-b` et `reliability-final-viewer-carpinteria-a` contiennent les superpositions, les plans et les captures. `reliability-opening-filter-final.json` conserve les effectifs de l’audit du filtre.

## Décision sur l’entraînement

L’oracle réussit sur 15 des 16 images où la production adaptative échoue. Le manque d’évidence géométrique utilisable en entrée du reconstructeur domine donc ce bilan. Cette comparaison agrège les erreurs du réseau et les pertes de vectorisation. Par exemple, à 640, 107 portes sur 128 sont appariées en sortie du décodeur, contre 59 après placement et attachement. Le choix des données et l’amélioration des murs et des pièces doivent accompagner toute expérience sur le réseau.

Un second diagnostic remplace un seul groupe de contours à la fois, après la sélection adaptative, en conservant les jonctions détectées. Sur les 16 échecs, remplacer les pièces et zones extérieures rétablit 3 topologies et réduit le nombre d’erreurs sur 14 plans. Le remplacement des murs et garde-corps rétablit 1 topologie et réduit les erreurs sur 7 plans. Le remplacement des baies ne rétablit aucune topologie et réduit les erreurs sur 3 plans. Les hybrides peuvent désaligner les contours entre eux. Ils indiquent que le travail sur les régions intérieures devrait passer avant un entraînement ciblé sur les seules baies. Les résultats par plan sont dans `reliability-diagnostic-swaps.json`.

La topologie est suffisamment fiable pour évaluer un petit pilote supervisé une fois le jeu de mesure gelé. La cohorte actuelle a guidé les réglages, donc le gain du pilote devra être mesuré sur des plans disjoints. Garder l’apprentissage dans `train.txt`, réserver les plans de développement séparément et conserver `test.txt` pour l’évaluation finale. Comparer les poids actuels, la vectorisation améliorée et les nouveaux poids à géométrie et sélection figées. Mesurer les gains sur les topologies et les JSON métriques en plus des masques. Les expériences de cette contribution ont été exécutées sur CPU.

## Reproduction et tests

```powershell
$e = '.local-review/experiments'
$cv = '.\.venv-cv\Scripts\python.exe'
$cohort = 'docs/cubicasa-compatible-val20.json'
$reviews = 'docs/cubicasa-compatible-val20-reviews.json'
foreach ($r in 512, 640, 768) {
  $env:ARCHIGEN_CV_RESOLUTION = "$r"
  & $cv -m plan_import.benchmark "$e/dataset" --selection $cohort --reviews $reviews --prediction-cache "$e/raw-predictions" --artifacts 20 --output "$e/current-$r"
}
& $cv -m plan_import.benchmark "$e/dataset" --stage architecture --selection $cohort --reviews $reviews --adaptive-replay "$e/current-512" "$e/current-640" "$e/current-768" --artifacts 20 --output "$e/current-adaptive"
& $cv -m plan_import.oracle "$e/dataset" --selection $cohort --reviews $reviews --output "$e/current-oracle"
```

154 tests Python ont réussi et 4 ont été ignorés dans l’environnement applicatif. Les 21 tests CV isolés et les 17 tests JavaScript ont réussi. Les quatre imports navigateur du tableau ont également testé la conservation de la maquette lors de l’envoi d’une image invalide.
