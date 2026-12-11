# Importer un plan et obtenir une maquette 3D

Réservez cet outil aux démonstrations supervisées. Vérifiez le résultat sur le dessin d’origine, même si la validation réussit.

1. **Préparer le dessin.** Utilisez un PNG ou JPEG lisible qui montre un seul niveau. Le profil prend en charge les murs droits orthogonaux et les pièces représentables par des rectangles. Gardez une cote lisible si vous voulez un résultat en mètres.
2. **Analyser l’image.** Sélectionnez le fichier puis **Analyser / importer**. Sans cote, vous pouvez examiner le résultat en pixels. La maquette déjà affichée appartient au plan précédent tant qu’un nouvel import métrique n’a pas abouti.
3. **Comparer au dessin.** Alternez les détections et les pièces, murs et baies ajustés. Les détections comprennent aussi les éléments écartés lors de l’ajustement. Pour un résultat automatique, ouvrez **Corriger les détections**. Si la géométrie est invalide mais exploitable, le panneau **Réparation** apparaît directement. Les pointillés orange signalent les éléments à vérifier.
4. **Corriger les écarts visibles.** Cliquez sur **Sélectionner sur le plan**, puis sur un élément, ou choisissez-le dans la liste. La sélection apparaît en rose et les corrections en vert. Pour déplacer ou redimensionner un élément, retracez son rectangle avec deux coins opposés. Utilisez **Écarter la détection** pour le retirer ou **Ajouter** dans la liste pour dessiner un élément oublié.
5. **Vérifier en pixels.** Cliquez sur **Vérifier les corrections en pixels** après chaque groupe de modifications. Le brouillon reste modifiable si des erreurs persistent. Contrôlez les pièces principales, les cloisons, l’entrée et chaque ouverture sur l’image, même si la géométrie est valide. Une erreur d’association ou une omission peut passer inaperçue.
6. **Calibrer et exporter.** Hors du mode de tracé, cliquez sur les deux extrémités d’une cote connue et entrez leur distance en mètres. Cliquez sur **Analyser / importer**. Après validation, comparez les vues 2D et 3D au dessin, puis utilisez **Télécharger le JSON métrique validé**. Une nouvelle correction ou calibration exige une nouvelle validation. Sans dimension vérifiée, conservez l’aperçu en pixels.

## Ordre conseillé pour les réparations

- **Murs.** Choisissez **Ajuster une extrémité** et cliquez à la jonction visible. Le bout le plus proche se déplace sur l’axe du mur. Pour changer l’épaisseur ou l’orientation, retracez la bande du mur.
- **Pièces.** Utilisez **Diviser verticalement** ou **Diviser horizontalement**, puis cliquez sur la séparation. Vérifiez les deux rectangles obtenus. Tracez séparément la cloison si elle figure sur le dessin. Si **Conserver les pièces proposées** apparaît, comparez les rectangles surlignés au dessin avant de retracer le reste du contour.
- **Portes et fenêtres.** Une pause après la modification d’un mur relance la vérification en pixels et actualise les baies. Sélectionnez une baie signalée ou ajoutez-en une. Choisissez son mur, vérifiez le surlignage, puis cliquez sur **Placer la baie** et marquez ses deux extrémités. Contrôlez les pièces desservies de chaque côté. Si le mur manque, réparez-le d’abord.
- **Baies proposées.** Comparez les pointillés à la porte ou à la fenêtre sur le dessin. Si le tracé correspond, utilisez **Confirmer cette baie**. Vous pouvez aussi la retracer ou l’écarter. Une baie confirmée doit encore passer les contrôles de rattachement.

**Échap** annule le tracé en cours. **Annuler la dernière correction** restaure le brouillon précédent. Vous pouvez reprendre les ajouts dans la liste. Le brouillon accepte 128 corrections en cours et se perd si vous changez d’image ou rechargez la page.

Si une image est refusée, essayez une version plus nette qui isole le niveau entier. Si vous devez deviner des ouvertures ou redessiner presque tout le logement, interrompez l’import et demandez un dessin plus précis.
