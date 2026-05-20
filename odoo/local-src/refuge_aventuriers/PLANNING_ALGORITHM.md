# Algorithme de planning des employés (SAE 3.6)

Moteur **dynamique** du module `refuge_aventuriers` : aucun planning figé n’est injecté à la génération. Chaque clic sur **Générer** lance de nouveaux tirages aléatoires.

## Contraintes métier (SAE)

| Règle | Implémentation |
|-------|----------------|
| 4 employés Refuge (CDI 24 h/sem.) | `hr.employee.search_refuge_plannable()` |
| Lundi fermé | Créneaux d’ouverture société |
| 1 employé par créneau ouvert | Backtracking créneau par créneau |
| Disponibilités O / X / ~ | `refuge.employee.availability` |
| Préférences horaires | Score de chevauchement préférence / créneau |
| ≤ 24 h/semaine / employé | `_can_assign_employee_to_slot` |
| ≤ 10 h/jour / employé | idem |
| ≥ 11 h entre 2 shifts du même employé | Repère absolu `_to_absolute_hours` |
| Chevauchement jour/soir autorisé | Deux employés différents (passation de poste) |

## Données d’entrée (temps réel)

- **Employés** : fiches `hr.employee` (heures contractuelles, poste, préférences).
- **Disponibilités** : `refuge.employee.availability` par jour (O, ~, X).
- **Ouverture** : `refuge.company.opening.day` → `refuge.company.opening.slot` (horaires jour/soir réels).

Les constantes `REFUGE_OPTIMAL_WEEK_SHIFTS` dans `refuge_reference_data.py` servent uniquement à l’**import initial / modèle type**, pas à la génération automatique.

## Algorithme (chaque clic « Générer »)

1. Charger les créneaux d’ouverture et les employés planifiables.
2. Répéter jusqu’à **80 tentatives** ou **12 plannings distincts** :
   - Mélanger l’ordre des créneaux (`shuffle`).
   - **Backtracking** : pour chaque créneau, lister les employés **légalement** assignables.
   - Choisir l’ordre d’essai avec **score métier + bruit aléatoire** (0–35 pts) pour diversifier les solutions.
   - 40 % du temps, mélanger aussi l’ordre des candidats (exploration plus large).
3. Dédupliquer par signature (jour, horaires, employé).
4. Trier par score global, garder les 12 meilleurs.
5. **Mélanger l’ordre des propositions** affichées (navigation ◀ ▶).
6. Appliquer la première proposition du lot (différente à chaque génération).

### Score d’un candidat sur un créneau

| Critère | Points |
|---------|--------|
| Marge restante vers 24 h contractuelles | jusqu’à +288 |
| Dépassement plafond hebdo | −80 |
| Disponibilité **O** | +25 |
| Disponibilité **~** | +8 |
| Chevauchement préférence / créneau | jusqu’à +12 |
| Barman sur créneau jour | +4 |
| Barmaid sur créneau soir | +3 |
| **Bruit aléatoire** (diversification) | 0 à +35 |

## Actions interface

| Action | Effet |
|--------|-------|
| **Générer** | Nouveau lot aléatoire de propositions valides |
| **Proposition préc./suiv.** | Parcourt le lot mémorisé |
| **Reprendre modèle** | Copie l’emploi du temps type société |
| **Valider** | Semaine `validated` |

## Fichiers

| Fichier | Rôle |
|---------|------|
| `models/refuge_schedule.py` | `_search_random_plans`, `_build_plan_backtrack` |
| `models/refuge_app_service.py` | `generate_planning_week` |
| `static/src/backend/refuge_control_center.js` | Bouton Générer |
