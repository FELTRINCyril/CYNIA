# Architecture OWL - Refuge des Aventuriers

Ce document decrit l'architecture des applications OWL du projet.

## 1) Commande sur table

### Frontend client (public)
- Route HTML: `/refuge/menu/<token>`
- Donnees menu: `/refuge/menu/data/<token>` (JSON)
- Creation commande: `/refuge/order/create` (JSON)

### Composants
- `RefugeTableApp` (orchestrateur: etat global, chargement, envoi commande)
- `RefugeMenuList` (affichage menu par categories, interactions +/-)
- `RefugeCartPanel` (panier, total, saisie client/note, validation)

### Etat et flux
- Etat OWL local via `useState`.
- Chargement initial via `onWillStart`.
- Gestion d'erreurs reseau utilisateur avec message visible.

## 2) Espace barman

### Composant
- `RefugeBarmanDashboard`

### Fonctionnement temps reel
- Polling toutes les 5 secondes (conforme contrainte <= 10s).
- Recuperation des commandes non annulees.
- Changement d'etat commande (`pending` -> `preparing` -> `ready`) via ORM.

## 3) Planning

### Composant
- `RefugeScheduleDashboard`

### Fonctionnalites
- Saisie/edition des disponibilites.
- Generation automatique de planning.
- Validation ou edition manuelle de shifts.

## 4) Integration backend

Les applications OWL ecrivent dans les memes modeles Odoo que le reste de l'instance:
- `refuge.service.order` / `refuge.service.order.line`
- `refuge.schedule.week` / `refuge.schedule.shift`
- `refuge.employee.availability`

## Schema simplifie des flux

```mermaid
flowchart LR
  Client[Client mobile] -->|/refuge/menu/token| WebPage[Page OWL table]
  WebPage -->|JSON RPC| Ctrl[Controller main.py]
  Ctrl -->|create| SO[refuge.service.order]

  Barman[Dashboard barman OWL] -->|polling 5s| SO
  Barman -->|set state| SO

  Planner[Dashboard planning OWL] --> AV[refuge.employee.availability]
  Planner --> SW[refuge.schedule.week]
  Planner --> SS[refuge.schedule.shift]
  SW -->|generation| SS
```
