# Notice d'utilisation AfriCXR-AI

## Objet de l'outil
AfriCXR-AI est un outil d'aide à la décision pour la lecture des radiographies thoraciques. Il ne pose pas de diagnostic. Il produit des scores de suspicion entre 0 et 1, une carte d'attention et un niveau de priorité. Toute conclusion engage le professionnel de santé qui valide l'examen.

## Interprétation des scores
Un score est une probabilité calibrée de présence d'une anomalie radiologique. Il est comparé au seuil local de l'établissement : au-dessus du seuil, l'anomalie est signalée comme suspectée. Un score élevé de tuberculose signale une radiographie compatible avec une suspicion de tuberculose ; il doit toujours être confirmé par un test de confirmation biologique selon le parcours diagnostique standard. Un score sous le seuil ne signifie pas que la radiographie est normale.

## Seuil local
Le seuil local est ajusté au contexte du centre (objectif de dépistage actif à haute sensibilité, ou de triage). Il est proposé, validé par un médecin référent puis activé par l'administrateur. Chaque analyse mémorise la version du seuil appliqué.

## Abstention
L'IA s'abstient lorsque son incertitude dépasse le seuil d'incertitude (0,30 par défaut). L'examen est alors marqué « Non concluant » et aucun score n'est mis en avant. Causes fréquentes : image limite (rotation, inspiration insuffisante, exposition), incidence inhabituelle, population ou appareil peu représentés dans les données d'entraînement. Conduite : lecture humaine obligatoire et, si la qualité est en cause, nouvelle acquisition.

## Carte d'attention
La carte d'attention est calculée par occlusion : on masque l'image morceau par morceau et on mesure de combien le score du modèle baisse. Elle colore les zones qui ont le plus influencé le score d'une classe. Elle n'est pas une délimitation de la lésion : elle aide à vérifier que le modèle s'appuie sur une région pertinente des champs pulmonaires. Une attention située hors des poumons (marqueurs, bords de l'image) doit faire douter du résultat.

## Contrôle qualité
Avant toute prédiction, l'image est contrôlée : exposition, contraste, résolution, cadrage. Une image « Insuffisante » ne reçoit aucun score, sauf analyse forcée par un radiologue avec motif ; le rapport mentionne alors l'avertissement qualité. Une image « Limite » est analysée mais doit être lue avec prudence.

## Priorités
Le niveau de priorité est calculé par des règles explicites : qualité insuffisante, non concluant, urgent (pneumothorax suspecté), prioritaire (tuberculose, pneumonie ou épanchement suspectés), standard (aucune classe au-dessus du seuil). « Standard » ne signifie jamais « normal » : l'examen doit toujours être validé.

## Limites de l'outil
Les performances annoncées ne valent que pour les populations, appareils et incidences représentés dans la validation externe du modèle (voir la carte du modèle). L'outil n'est pas validé chez l'enfant tant que la carte du modèle ne le mentionne pas. Les classes couvertes sont : tuberculose, pneumonie, opacité pulmonaire, épanchement pleural, pneumothorax, cardiomégalie. Toute autre anomalie (masse, fracture, corps étranger…) n'est pas recherchée par l'IA.

## Validation et rapport
Le rapport final n'existe qu'après validation humaine : Confirmer, Modifier ou Rejeter, avec une conclusion. Toute modification après validation crée une nouvelle version du rapport ; la précédente reste consultable et marquée « remplacée ».
