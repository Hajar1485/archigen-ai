# plan_import : image de plan → Plan JSON commun

`import_plan(image: bytes, known_dimension_m: float | None) -> dict` est implémenté dans `__init__.py`
(première version, traitement d'image classique, sans réseau de neurones).

## Ce qui est géré
Image PNG/JPEG d'un plan **propre** : traits sombres sur fond clair (le fond sombre est inversé), vue de dessus
alignée sur l'image, pièces rectangulaires fermées, portes et fenêtres dessinées comme des interruptions du trait de mur
(jusqu'à 2,5 m). Le texte et les petites marques sont ignorés.

## Convention d'échelle
`known_dimension_m` = **largeur extérieure du bâtiment** (bord extérieur des murs, de gauche à droite). Cette
convention fournit l'association longueur réelle ↔ deux points de l'image que la signature seule ne porte pas ; elle est
consignée dans `import_metadata.scale_provenance`. Le haut de l'image est supposé être le nord (`orientation_status="assumed"`).
Sans cette dimension, l'API répond `422 invalid_image`.

## Étapes
Seuillage d'Otsu → murs (pixels sombres) → comblement des interruptions dans l'alignement des murs → pièces = zones
claires fermées, remplacées par leur rectangle → murs extérieurs et cloisons déduits des écarts entre pièces (grille de
1 cm, faces et axes alignés : le profil `completed=true` est valide) → ouvertures = interruptions comblées.

## Limites connues (renvoyées dans `warnings`)
- Pièces en L ou courbes : approchées par leur rectangle englobant ; en cas de chevauchement, une des zones est ignorée.
- Toute ouverture en façade est prise pour une **fenêtre** : la porte d'entrée n'est pas distinguée.
- Types de pièces inconnus (`other`), noms « Pièce n ». Pas de lecture des cotes ni du texte.
- Photos, plans scannés inclinés, plans hachurés ou très annotés : non gérés.

## Évolution possible
Segmentation par réseau (CubiCasa5K) pour les plans réels, détection de l'orientation et de la porte d'entrée,
lecture d'une cote dans l'image pour fixer l'échelle sans saisie. Images d'essai : `data/examples/plan_images/`.
