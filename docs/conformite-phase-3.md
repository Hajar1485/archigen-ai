# Phase 3 — Interface et rapports réglementaires

## Parcours

- Dans **Source du plan**, choisir **Habitat économique — Maroc** pour appliquer ce profil. Saisir la référence officielle de désignation et, si elle est connue, la distance vérifiée à la côte et sa source. **Sans adaptation réglementaire** conserve le parcours historique. Le profil économique concerne les zones officiellement désignées.
- La génération affiche le programme initial et le programme corrigé, les ajustements avant/après et leurs références. Une demande infaisable affiche les alternatives renvoyées par le solveur et conserve le dernier plan affiché.
- Après calibration d’un import, consulter les quatre statuts dans **Conformité réglementaire**. Pour préciser la pièce principale, l’usage ou la hauteur libre vérifiée, ouvrir **Renseigner les preuves de l’import** puis **Réévaluer le plan**. Une nouvelle calibration évalue le nouveau plan et demande de revoir les preuves par espace. La réévaluation des preuves conserve le JSON architectural intact.
- **Localiser** active la surbrillance des éléments liés au contrôle dans les deux vues. La case **Surbrillance dans les vues 2D et 3D** permet de la retirer. Les matériaux d’origine sont conservés.
- **Télécharger le rapport PDF** exporte en français le projet, le profil, la version du catalogue, les résultats, leurs références cliquables et les informations manquantes. Le rapport précise qu’il ne constitue ni une approbation architecturale officielle ni une autorisation de construire.

## Intégration

Les deux parcours réutilisent les [contrats de phase 2](conformite-phase-2.md). `POST /api/plan/compliance` réévalue un plan importé calibré à partir du contexte révisé et renvoie uniquement l’objet `regulation`. `POST /api/plan/compliance/report` génère le PDF à partir du résultat affiché. Installer les dépendances de `requirements.txt` pour disposer de ReportLab.

L’interface de preuves couvre les usages, la pièce principale et les hauteurs sous plafond horizontal. Les cotes vérifiées de fenêtres et les plafonds inclinés restent disponibles dans le contrat API. Les contrôles d’implantation, la ventilation et les autres limites signalées en phase 2 demandent toujours les preuves du dossier. Les vérifications qualifient les contrôles effectués à l’échelle des éléments.

## Vérification

- **254 tests Python et 17 tests JavaScript réussis**. La suite Python complète a été exécutée avec les dépendances CV locales.
- Le scénario navigateur de phase 3 couvre génération standard, adaptations, infaisabilité, import calibré, résultats indéterminés, mise à jour des preuves et de la calibration, surbrillance réversible, téléchargement PDF et affichage mobile. Il utilise le solveur et le moteur réels avec des fixtures de programme et de détection.
- Les suites navigateur existantes ont également validé le visualiseur Three.js, les deux parcours thermiques et l’import avec le modèle CV local, y compris la réévaluation sous le profil économique avec les preuves simulées du test.
- Les deux exemples PDF ont été rendus page par page. Le texte, les comparateurs et les liens réglementaires ont été vérifiés.

Pour rejouer le scénario navigateur, démarrer `python -m uvicorn tests.browser.regulatory_app:app`, puis exécuter `node tests/browser/regulatory.mjs`. Le scénario accepte `ARCHIGEN_URL` et `ARCHIGEN_PHASE3_ARTIFACT_DIR`. Pour le test du modèle CV réel, démarrer `api.main:app` et activer `ARCHIGEN_TEST_ECONOMIC=1` avec `tests/browser/import.mjs` et un dessin calibrable. L’implémentation principale est dans le commit local `146ff01`.
