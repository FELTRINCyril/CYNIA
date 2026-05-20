# Refuge des Aventuriers

Addon Odoo 17 pour la SAE "Le Refuge des Aventuriers".

## Ce que fait le module

- Charge automatiquement les donnees du fichier `Refuge des Aventuriers - Donnees.xlsx`.
- Force les URLs publiques et QR codes sur `http://localhost:8071`.
- Cree les produits, clients, fournisseurs et employes.
- Ajoute des donnees de demonstration supplementaires pour faciliter les tests.
- Configure les BOM phantom des cocktails et des verres d'alcool.
- Initialise les stocks et les regles de reapprovisionnement.
- Ajoute une logique de fidelite visible dans le POS.
- Expose une page publique de commande sur table.
- Ajoute un tableau barman OWL.
- Ajoute un tableau de planning OWL avec proposition automatique.

## Routes utiles

- `/refuge/menu/<token>` : page mobile de commande sur table.
- `Refuge des Aventuriers > Exploitation > Espace Barman` : tableau temps reel.
- `Refuge des Aventuriers > Exploitation > Planning` : planning OWL.

## Acces local

- URL locale de test : `http://localhost:8071`

## Documentation detaillee

- Voir `MODULE_EXPLICATION_COMPLETE.md` pour une explication complete du module, de son architecture, des donnees importees et des choix techniques.

## Hypotheses metier

- Les cocktails consomment les ingredients en fractions d'unites de stock.
- Le planning signale explicitement quand toutes les contraintes ne peuvent pas etre satisfaites.
- Avec 4 employes a 24 h/semaine et une ouverture de 90 h/semaine (plus renforts soir), la couverture integrale peut rester impossible ; voir `PLANNING_ALGORITHM.md`.
