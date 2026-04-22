# Project Brief — SAE 6.Integ.01

## Contexte

Le projet repond au besoin du bar **Le Refuge des Aventuriers** de quitter EBP pour une solution Odoo extensible et adaptee a une petite structure.

## Mission

Deux axes paralleles:

1. **Integration Odoo**
   - Contacts, fidelite, inventaire, achats, POS.
2. **Developpement OWL**
   - Commande sur table via QR.
   - Espace barman en temps reel.
   - Planning employes avec generation.

## Exigences metier principales

- Fidelite: 1 point/euro, paliers 50/100/200, expiration 6 mois.
- Produits: 47 references, categories coherentes, BoM cocktails.
- Reappro: seuils mini + prise en compte delais fournisseurs.
- POS + commande table: cohabitation sur les memes modeles Odoo.
- Planning:
  - max 10h/jour,
  - min 11h de repos entre shifts,
  - respect des 20h/semaine,
  - couverture des horaires d'ouverture.

## Livrables cibles

- Modele de donnees.
- Odoo configure et coherent.
- App OWL commande.
- App OWL planning.
- Documentation + journal IA.

## Statut repository

Le repository contient:

- la configuration runtime Odoo/Docker,
- le module metier `refuge_aventuriers`,
- les assets OWL et vues XML,
- les donnees d'exemple/alimentation.

