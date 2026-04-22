# Gestion de projet GitHub - CYNIA

Ce document décrit l'organisation Agile mise en place sur le repository `FELTRINCyril/CYNIA` pour la SAE **Le Refuge des Aventuriers**.

## Vue d'ensemble

La gestion de projet repose sur 3 niveaux:

- **Labels**: qualification rapide des tickets (type de travail).
- **Milestones**: regroupement par jalons (M1 -> M5).
- **Project Board**: pilotage opérationnel (statut, priorite, effort, sprint).

Projet GitHub utilise:

- `CYNIA - SAE6 Pilotage Agile`
- URL: `https://github.com/users/FELTRINCyril/projects/2`

## Labels et couleurs

Labels metier definis pour le projet:

- `epic` (`#5319E7`): ticket macro (gros bloc fonctionnel).
- `odoo-config` (`#1D76DB`): configuration modules Odoo.
- `owl-frontend` (`#FBCA04`): developpement UI/UX OWL.
- `backend` (`#0E8A16`): Python/Odoo models/services/controllers.
- `documentation` (`#0075CA`): livrables, guides, README, schemas.
- `bug` (`#D73A4A`): anomalies/corrections.

## Milestones (jalons)

Les jalons representent les phases attendues de la SAE:

- **M1 : Modelisation & Initialisation**
  - Inclut le Livrable 1 (modele de donnees).
- **M2 : Integration Odoo**
  - POS, fidelite, achats, nomenclatures cocktails.
- **M3 : App OWL - Commande sur table**
  - Interface client QR + espace barman temps reel.
- **M4 : App OWL - Planning automatique**
  - Contraintes legales (10h/j, 11h repos, 20h hebdo).
- **M5 : Documentation & Livrables**
  - Inclut le Livrable 5 (`AI_LOG.md`) + soutenance.

## Structure des tickets

Chaque issue contient:

- un **titre explicite** (souvent prefixe par `[M#]` ou `[EPIC][M#]`),
- une **description** orientee user story/contexte,
- une **checklist** de criteres d'acceptation `[ ]`,
- un **label** principal (ou plusieurs),
- une **milestone** obligatoire.

Convention:

- Les tickets `EPIC` servent de conteneur fonctionnel.
- Les tickets non-EPIC sont les taches executables.

## Project Board - workflow

Le board utilise un champ **Status**:

- `Todo`: non demarre.
- `In Progress`: en cours.
- `Done`: termine.

Regle pratique:

- Toujours limiter le nombre de tickets `In Progress`.
- Passer en `Done` uniquement si la checklist d'acceptation est validee.

## Champs de priorisation

Deux champs custom ont ete ajoutes:

### Priorite

- `P0 Critique`: bloqueur, impact majeur, a traiter immediatement.
- `P1 Haute`: prioritaire pour le sprint en cours.
- `P2 Moyenne`: important mais non bloquant.
- `P3 Basse`: opportuniste / confort.

### Effort

- `S`: tache courte (faible charge).
- `M`: tache standard.
- `L`: tache large (plusieurs sous-etapes).
- `XL`: tache tres large (a re-decouper si possible).

## Planification par sprint

Champ `Sprint` configure:

- `Sprint 1`
- `Sprint 2`
- `Sprint 3`
- `Backlog`

Usage recommande:

- **Sprint 1**: socle (M1/M2 prioritaire).
- **Sprint 2**: commande table OWL (M3).
- **Sprint 3**: planning OWL (M4).
- **Backlog**: documentation finale et finitions (M5), ou items deferes.

## Regles de pilotage recommandees

- Chaque ticket doit avoir: `Milestone + Label + Priorite + Effort + Sprint`.
- Commencer par les tickets a plus forte valeur metier (`P0`, `P1`).
- Eviter les tickets trop gros: decouper les `L/XL` en sous-taches.
- Faire des revues rapides de board (quotidien ou hebdo selon rythme).
- Relier les commits/PR aux issues (`Fixes #xx`, `Refs #xx`).

## Lien avec la soutenance

Le board sert de preuve de:

- la demarche Agile,
- la tracabilite des decisions,
- la couverture du cahier des charges,
- la progression des livrables.

Pour la soutenance, il est conseille de montrer:

- la vue Milestones (avancement par phase),
- la vue Project (status + priorite),
- quelques issues avec checklists cochees.

