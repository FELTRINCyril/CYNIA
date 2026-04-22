# Journal IA

## Entree 1 - Structure du module
- Prompt utilise: "Propose une architecture Odoo 17 pour gerer clients, fidelite, tables, commandes bar, planning employes et app OWL."
- Ce que l'IA a produit: Proposition de modeles (`refuge.table`, `refuge.service.order`, `refuge.schedule.week`) et dependances Odoo.
- Ce qu'on a modifie: Ajout de contraintes metier specifiques au bar, et ajustement des menus/actions pour un usage concret en exploitation.
- Ce qu'on a appris: La proposition initiale est utile pour demarrer, mais l'adaptation metier reste indispensable.

## Entree 2 - Fidelite POS
- Prompt utilise: "Comment etendre le POS Odoo 17 pour appliquer des paliers de fidelite personnalises ?"
- Ce que l'IA a produit: Patch JS OWL avec bouton de recompense et export JSON de commande.
- Ce qu'on a modifie: Ajout d'un produit technique, encadrement des montants, synchronisation des points cote serveur.
- Ce qu'on a appris: Il faut toujours verrouiller la logique metier cote Python, pas seulement dans le frontend POS.

## Entree 3 - Parsing Excel
- Prompt utilise: "Donne une methode sans dependance externe pour lire un fichier XLSX dans Python."
- Ce que l'IA a produit: Approche `zipfile + xml.etree.ElementTree`.
- Ce qu'on a modifie: Gestion des `sharedStrings`, types de cellules, et fallback si fichier source absent.
- Ce qu'on a appris: Le parsing natif est possible, mais demande une gestion stricte des cas limites.

## Entree 4 - App OWL commande sur table
- Prompt utilise: "Refactorise une app OWL monolithique en composants reutilisables."
- Ce que l'IA a produit: Separation en composants Menu et Panier.
- Ce qu'on a modifie: Ajout de gestion d'erreurs reseau utilisateur et callbacks explicites parent/enfant.
- Ce qu'on a appris: Le decoupage facilite les tests et rend l'evolution de l'interface plus simple.

## Entree 5 - Planning et contraintes legales
- Prompt utilise: "Quelles validations ajouter pour garantir 10h max/jour et 11h de repos entre shifts dans Odoo ?"
- Ce que l'IA a produit: Exemples de `@api.constrains` sur le modele de shift.
- Ce qu'on a modifie: Controle anti-chevauchement, repos minimal, duree max, et presence obligatoire d'un barman sur chaque creneau.
- Ce qu'on a appris: Les contraintes doivent couvrir la generation automatique ET les editions manuelles.

## Entree 6 - Dashboard barman temps reel
- Prompt utilise: "Ajoute un auto-refresh OWL robuste avec message utilisateur en cas d'erreur."
- Ce que l'IA a produit: Pattern polling + `try/catch`.
- Ce qu'on a modifie: Affichage des erreurs reseau dans l'UI et ajout de l'heure de commande.
- Ce qu'on a appris: Sans gestion d'erreur, le polling masque les pannes et degrade l'experience.
