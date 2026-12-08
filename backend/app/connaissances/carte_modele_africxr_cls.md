# Carte du modèle africxr-cls (version de démonstration)

## Statut
Version de démonstration du site. Les scores sont simulés par le service d'inférence de développement ; ils ne proviennent pas d'un modèle entraîné et ne doivent jamais être utilisés pour une décision clinique. Cette carte sera remplacée par la carte officielle livrée avec le paquet signé du modèle.

## Usage prévu
Aide à la lecture de radiographies thoraciques de face (PA ou AP) chez l'adulte, en centre de santé, par un professionnel formé.

## Interprétation
Le score de chaque classe est une probabilité calibrée entre 0 et 1, affichée avec deux décimales. La décision « au-dessus du seuil » dépend du seuil local actif. Les localisations (boîtes) indiquent les régions associées aux classes suspectées.

## Limites connues
Données de validation africaines à constituer (niveau 5 du Blueprint). Non validé chez l'enfant. Non validé sur les photos de films radiographiques prises au téléphone (images secondaires) : prudence renforcée.
