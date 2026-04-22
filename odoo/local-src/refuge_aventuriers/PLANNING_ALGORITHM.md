# Algorithme de planning

## Principe

Le module genere une proposition hebdomadaire a partir de deux shifts par jour ouvert :

- `10:00 -> 17:30`
- `17:30 -> 01:00`

## Contraintes appliquees

- maximum `10 h` sur une meme journee ;
- minimum `11 h` de repos entre deux shifts ;
- respect du plafond contractuel hebdomadaire `refuge_weekly_hours` ;
- lundi exclu ;
- preference employee prise en compte dans le score.

## Strategie

Pour chaque shift, le moteur :

1. filtre les employes incompatibles ;
2. score les candidats selon disponibilite, preference horaire, charge actuelle et poste ;
3. affecte le meilleur candidat ;
4. enregistre un avertissement si aucun candidat n'est eligible.

## Point important

Les donnees fournies creent une impossibilite structurelle :

- besoin minimal d'ouverture : `6 jours * 15 h = 90 h`
- capacite contractuelle totale : `4 employes * 20 h = 80 h`

Le module ne masque pas cette contradiction. Il genere le meilleur planning possible et remonte les heures non couvertes dans `warning_text` et `uncovered_hours`.
