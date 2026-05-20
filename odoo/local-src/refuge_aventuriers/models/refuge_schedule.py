import copy
import random
from datetime import time, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .refuge_reference_data import REFUGE_REFERENCE_EMPLOYEES

REFUGE_DEFAULT_WEEKLY_HOURS = 24.0
REFUGE_SHIFT_BLOCK_HOURS = 7.5
REFUGE_MAX_PLANNING_ALTERNATIVES = 12
REFUGE_RANDOM_PLAN_ATTEMPTS = 80


class RefugeScheduleWeek(models.Model):
    _name = "refuge.schedule.week"
    _description = "Planning hebdomadaire Refuge"
    _order = "week_start desc, id desc"

    name = fields.Char(required=True, copy=False, default="Nouveau planning")
    week_start = fields.Date(required=True, default=lambda self: fields.Date.today())
    state = fields.Selection([("draft", "Brouillon"), ("validated", "Valide")], default="draft")
    customized = fields.Boolean(
        "Semaine personnalisee",
        default=False,
        help="Si coche, le modele hebdomadaire ne remplace plus automatiquement cette semaine.",
    )
    warning_text = fields.Text("Alertes")
    shift_ids = fields.One2many("refuge.schedule.shift", "week_id")
    uncovered_hours = fields.Float("Heures non couvertes", readonly=True)
    proposal_alternatives = fields.Json(
        "Propositions de planning",
        copy=False,
        help="Liste des plannings valides generes (JSON), conservee pour parcourir les alternatives.",
    )
    proposal_index = fields.Integer(
        "Proposition active",
        default=0,
        copy=False,
        help="Index de la proposition affichee dans proposal_alternatives.",
    )
    proposal_count = fields.Integer(
        "Nombre de propositions",
        compute="_compute_proposal_count",
    )

    @api.model
    def _current_monday(self):
        today = fields.Date.today()
        return today - timedelta(days=today.weekday())

    @api.model
    def _to_absolute_hours(self, weekday, hour_value):
        """Repere monotone : fin de soir (25h) = lendemain 01h pour le repos legal."""
        weekday = int(weekday)
        hour_value = float(hour_value)
        if hour_value >= 24.0:
            return (weekday + 1) * 24.0 + (hour_value - 24.0)
        return weekday * 24.0 + hour_value

    def _is_past_week(self):
        self.ensure_one()
        return bool(self.week_start and self.week_start < self._current_monday())

    def _apply_company_template(self, company=None):
        self.ensure_one()
        if self.customized or self._is_past_week():
            return
        company = company or self.env.company
        template_lines = company.refuge_schedule_template_shift_ids.sorted(
            key=lambda line: (
                int(line.weekday),
                line.start_hour,
                0 if "barman" in (line.role or "").lower() else 1,
                line.employee_id.name or "",
            )
        )
        self.shift_ids.unlink()
        Shift = self.env["refuge.schedule.shift"].sudo()
        for line in template_lines:
            if not line.employee_id._is_refuge_plannable():
                continue
            shift_date = self.week_start + timedelta(days=int(line.weekday))
            Shift.with_context(refuge_skip_barman_check=True).create(
                {
                    "week_id": self.id,
                    "employee_id": line.employee_id.id,
                    "role": line.role or line.employee_id.job_id.name or "Equipe",
                    "date": shift_date,
                    "start_hour": line.start_hour,
                    "end_hour": line.end_hour,
                    "state": "proposed",
                }
            )

    @api.depends("proposal_alternatives")
    def _compute_proposal_count(self):
        for week in self:
            alternatives = week.proposal_alternatives or []
            week.proposal_count = len(alternatives) if isinstance(alternatives, list) else 0

    def action_generate_proposal(self):
        for week in self:
            week._generate_schedule()

    def action_cycle_proposal(self, step=1):
        for week in self:
            week._cycle_proposal(step)

    def action_validate(self):
        self.write({"state": "validated"})

    def action_reset_draft(self):
        self.shift_ids.unlink()
        self.write(
            {
                "state": "draft",
                "warning_text": False,
                "uncovered_hours": 0.0,
                "proposal_alternatives": False,
                "proposal_index": 0,
            }
        )

    def action_open_week_calendar(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Calendrier des shifts"),
            "res_model": "refuge.schedule.shift",
            "view_mode": "calendar,tree,form",
            "domain": [("week_id", "=", self.id)],
            "context": {"default_week_id": self.id},
            "target": "current",
        }

    @api.model
    def _is_barman_employee(self, employee):
        return "barman" in (employee.job_id.name or "").lower()

    @api.model
    def _slot_needs_second_staff(self, slot):
        return slot.get("label") == "Soir" or float(slot.get("start", 0)) >= 17.0

    @api.model
    def _weekly_cap(self, employee):
        return employee.refuge_weekly_hours or REFUGE_DEFAULT_WEEKLY_HOURS

    def _shift_duration(self, slot):
        return float(slot["end"]) - float(slot["start"])

    def _employee_availability_state(self, employee, weekday, for_template=False):
        if for_template:
            return "available"
        availability = self.env["refuge.employee.availability"].search(
            [("employee_id", "=", employee.id), ("weekday", "=", str(weekday))],
            limit=1,
        )
        if not availability:
            return "available"
        return availability.availability or "available"

    def _can_assign_employee_to_slot(
        self,
        employee,
        weekday,
        slot,
        planned_hours,
        day_hours,
        last_shift_end,
        shift_date,
        require_barman=False,
        barstaff_only=False,
        exclude_ids=None,
        for_template=False,
        skip_weekly_cap=False,
    ):
        exclude_ids = exclude_ids or set()
        if employee.id in exclude_ids:
            return False
        is_barman = self._is_barman_employee(employee)
        if barstaff_only and is_barman:
            return False
        if require_barman and not is_barman:
            return False
        duration = self._shift_duration(slot)
        if not skip_weekly_cap and planned_hours[employee.id] + duration > self._weekly_cap(employee) + 0.001:
            return False
        if day_hours.get((employee.id, shift_date), 0.0) + duration > 10.0 + 0.001:
            return False
        previous_end = last_shift_end.get(employee.id)
        absolute_start = self._to_absolute_hours(weekday, slot["start"])
        if previous_end is not None and absolute_start - previous_end < 11.0 - 0.001:
            return False
        if not for_template and self._employee_availability_state(employee, weekday) == "unavailable":
            return False
        return True

    def _register_slot_assignment(
        self, employee, slot, weekday, planned_hours, day_hours, last_shift_end, shift_date
    ):
        duration = self._shift_duration(slot)
        self.env["refuge.schedule.shift"].with_context(refuge_skip_barman_check=True).create(
            {
                "week_id": self.id,
                "employee_id": employee.id,
                "date": shift_date,
                "role": employee.job_id.name or "Equipe",
                "start_hour": slot["start"],
                "end_hour": slot["end"],
                "state": "proposed",
            }
        )
        planned_hours[employee.id] += duration
        day_hours[(employee.id, shift_date)] = day_hours.get((employee.id, shift_date), 0.0) + duration
        last_shift_end[employee.id] = self._to_absolute_hours(weekday, slot["end"])

    @api.model
    def _slot_sort_key(self, slot):
        return (int(slot["weekday"]), float(slot["start"]), float(slot["end"]))

    @api.model
    def _slot_period_key(self, slot):
        """Jour vs soir pour rapprocher le planning de reference."""
        return "evening" if float(slot.get("start", 0)) >= 17.0 else "day"

    def _score_assignment(self, employee, weekday, slot, planned_hours, for_template=False):
        target = self._weekly_cap(employee)
        done = planned_hours[employee.id]
        gap = max(0.0, target - done)
        score = gap * 12.0
        if done + self._shift_duration(slot) > target + 0.001:
            score -= 80.0
        state = self._employee_availability_state(employee, weekday, for_template=for_template)
        if state == "available":
            score += 25.0
        elif state == "on_request":
            score += 8.0
        availability = self.env["refuge.employee.availability"].search(
            [("employee_id", "=", employee.id), ("weekday", "=", str(weekday))],
            limit=1,
        )
        if availability:
            pref_start = availability.preferred_start if availability.preferred_start is not False else 10.0
            pref_end = availability.preferred_end or slot["end"]
            overlap_start = max(pref_start, slot["start"])
            overlap_end = min(pref_end, slot["end"])
            if overlap_end > overlap_start + 0.001:
                ratio = (overlap_end - overlap_start) / max(self._shift_duration(slot), 0.001)
                score += 12.0 * min(1.0, ratio)
        if self._is_barman_employee(employee) and slot.get("label") != "Soir":
            score += 4.0
        if float(slot.get("start", 0)) >= 17.0 and not self._is_barman_employee(employee):
            score += 3.0
        return score

    def _fresh_planning_state(self, employees):
        return {
            "planned_hours": {employee.id: 0.0 for employee in employees},
            "day_hours": {},
            "last_shift_end": {},
            "last_shift_end_stack": {employee.id: [] for employee in employees},
        }

    def _apply_assignment_to_state(self, employee, slot, weekday, state, shift_date):
        duration = self._shift_duration(slot)
        state["planned_hours"][employee.id] += duration
        state["day_hours"][(employee.id, shift_date)] = (
            state["day_hours"].get((employee.id, shift_date), 0.0) + duration
        )
        stack = state["last_shift_end_stack"].setdefault(employee.id, [])
        stack.append(state["last_shift_end"].get(employee.id))
        state["last_shift_end"][employee.id] = self._to_absolute_hours(weekday, slot["end"])

    def _rollback_assignment_from_state(self, employee, slot, weekday, state, shift_date):
        duration = self._shift_duration(slot)
        state["planned_hours"][employee.id] -= duration
        day_key = (employee.id, shift_date)
        state["day_hours"][day_key] = state["day_hours"].get(day_key, 0.0) - duration
        if state["day_hours"][day_key] <= 0.001:
            state["day_hours"].pop(day_key, None)
        stack = state["last_shift_end_stack"].get(employee.id) or []
        previous = stack.pop() if stack else None
        if previous is None:
            state["last_shift_end"].pop(employee.id, None)
        else:
            state["last_shift_end"][employee.id] = previous

    @api.model
    def _slot_to_key(self, slot):
        return (int(slot["weekday"]), float(slot["start"]), float(slot["end"]))

    def _assignment_slot_key(self, row):
        return (int(row["weekday"]), float(row["start_hour"]), float(row["end_hour"]))

    def _assignment_row(self, employee, slot, weekday):
        return {
            "weekday": weekday,
            "start_hour": float(slot["start"]),
            "end_hour": float(slot["end"]),
            "label": slot.get("label") or "",
            "employee_id": employee.id,
            "employee_name": employee.name,
            "role": employee.job_id.name or "Equipe",
        }

    def _state_from_assignments(self, employees, assignments, exclude_keys=None):
        exclude_keys = exclude_keys or set()
        state = self._fresh_planning_state(employees)
        for row in sorted(assignments, key=lambda item: (item["weekday"], item["start_hour"])):
            key = self._assignment_slot_key(row)
            if key in exclude_keys:
                continue
            weekday = int(row["weekday"])
            shift_date = self.week_start + timedelta(days=weekday)
            slot = {
                "weekday": weekday,
                "label": row.get("label") or "",
                "start": float(row["start_hour"]),
                "end": float(row["end_hour"]),
            }
            employee = employees.filtered(lambda item: item.id == row["employee_id"])[:1]
            if employee:
                self._apply_assignment_to_state(employee, slot, weekday, state, shift_date)
        return state

    def _all_candidates_for_slot(self, employees, slot, state, shift_date, for_template=False):
        weekday = int(slot["weekday"])
        candidates = []
        for employee in employees:
            if not self._can_assign_employee_to_slot(
                employee,
                weekday,
                slot,
                state["planned_hours"],
                state["day_hours"],
                state["last_shift_end"],
                shift_date,
                for_template=for_template,
            ):
                continue
            candidates.append(
                (
                    self._score_assignment(
                        employee, weekday, slot, state["planned_hours"], for_template=for_template
                    ),
                    employee.name,
                    employee,
                )
            )
        candidates.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in candidates]

    def _validate_assignments(self, assignments, slots, employees):
        if len(assignments) != len(slots):
            return False
        rows_by_key = {self._assignment_slot_key(row): row for row in assignments}
        state = self._fresh_planning_state(employees)
        for slot in sorted(slots, key=self._slot_sort_key):
            row = rows_by_key.get(self._slot_to_key(slot))
            if not row:
                return False
            employee = employees.filtered(lambda item: item.id == row["employee_id"])[:1]
            if not employee:
                return False
            weekday = int(slot["weekday"])
            shift_date = self.week_start + timedelta(days=weekday)
            if not self._can_assign_employee_to_slot(
                employee,
                weekday,
                slot,
                state["planned_hours"],
                state["day_hours"],
                state["last_shift_end"],
                shift_date,
            ):
                return False
            self._apply_assignment_to_state(employee, slot, weekday, state, shift_date)
        return True

    def _employee_preference_window(self, employee, weekday):
        availability = self.env["refuge.employee.availability"].search(
            [("employee_id", "=", employee.id), ("weekday", "=", str(weekday))],
            limit=1,
        )
        if availability:
            pref_start = availability.preferred_start if availability.preferred_start is not False else 10.0
            pref_end = availability._preferred_end_slot_hour()
        else:
            pref_start = employee.refuge_preferred_start or 10.0
            pref_end = employee._preferred_end_slot_hour()
        return float(pref_start), float(pref_end)

    @api.model
    def _is_flexible_preference(self, pref_start, pref_end):
        return pref_start <= 10.001 and pref_end >= 24.5

    def _score_candidate_sae(self, employee, weekday, slot, planned_hours, rng):
        """Score aligne sur l'algorithme OWL (filtre + preference + dispo + equilibre + aleatoire)."""
        pref_start, pref_end = self._employee_preference_window(employee, weekday)
        morning = float(slot.get("start", 0)) < 17.0
        score = 0.0
        if morning:
            if pref_start <= 10.001 and pref_end >= 18.0:
                score += 20.0
            elif self._is_flexible_preference(pref_start, pref_end):
                score += 15.0
        elif pref_start >= 16.0:
            score += 20.0
        elif self._is_flexible_preference(pref_start, pref_end):
            score += 15.0

        avail = self._employee_availability_state(employee, weekday)
        if avail == "available":
            score += 10.0
        elif avail == "on_request":
            score += 2.0

        score += self._weekly_cap(employee) - planned_hours[employee.id]
        score += rng.uniform(0, 5)
        return score

    def _build_greedy_plan_sae(self, slots, employees, rng):
        """Planning complet par backtracking (ordre jour puis matin/soir, comme le SAE)."""
        self.ensure_one()
        slots_list = sorted(slots, key=self._slot_sort_key)
        assignments = []

        def recurse(slot_index, state):
            if slot_index >= len(slots_list):
                return True
            slot = slots_list[slot_index]
            weekday = int(slot["weekday"])
            shift_date = self.week_start + timedelta(days=weekday)
            candidates = [
                employee
                for employee in employees
                if self._can_assign_employee_to_slot(
                    employee,
                    weekday,
                    slot,
                    state["planned_hours"],
                    state["day_hours"],
                    state["last_shift_end"],
                    shift_date,
                )
            ]
            if not candidates:
                return False
            scored = [
                (self._score_candidate_sae(employee, weekday, slot, state["planned_hours"], rng), employee)
                for employee in candidates
            ]
            scored.sort(key=lambda item: -item[0])
            for _, employee in scored:
                self._apply_assignment_to_state(employee, slot, weekday, state, shift_date)
                assignments.append(self._assignment_row(employee, slot, weekday))
                if recurse(slot_index + 1, state):
                    return True
                assignments.pop()
                self._rollback_assignment_from_state(employee, slot, weekday, state, shift_date)
            return False

        state = self._fresh_planning_state(employees)
        if recurse(0, state):
            return assignments
        return None

    def _search_random_plans(self, slots, employees):
        """Plusieurs plannings gloutons independants (nouveau tirage a chaque generation)."""
        self.ensure_one()
        seen = set()
        plans = []
        master_rng = random.Random()

        for attempt in range(REFUGE_RANDOM_PLAN_ATTEMPTS):
            if len(plans) >= REFUGE_MAX_PLANNING_ALTERNATIVES:
                break
            attempt_rng = random.Random(master_rng.random())
            plan = self._build_greedy_plan_sae(slots, employees, attempt_rng)
            if not plan or len(plan) != len(slots):
                continue
            signature = self._plan_signature(plan)
            if signature in seen:
                continue
            seen.add(signature)
            plans.append(plan)

        order_rng = random.Random()
        order_rng.shuffle(plans)
        return plans[:REFUGE_MAX_PLANNING_ALTERNATIVES]

    def _rank_candidates_for_slot(
        self, employees, slot, state, shift_date, for_template=False, tie_breaker=None
    ):
        weekday = int(slot["weekday"])
        candidates = []
        for employee in employees:
            if not self._can_assign_employee_to_slot(
                employee,
                weekday,
                slot,
                state["planned_hours"],
                state["day_hours"],
                state["last_shift_end"],
                shift_date,
                for_template=for_template,
            ):
                continue
            candidates.append(
                (
                    self._score_assignment(
                        employee, weekday, slot, state["planned_hours"], for_template=for_template
                    ),
                    tie_breaker(employee) if tie_breaker else 0,
                    employee.name,
                    employee,
                )
            )
        candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
        return [item[3] for item in candidates]

    def _plan_signature(self, assignments):
        return tuple(
            sorted(
                (
                    int(item["weekday"]),
                    float(item["start_hour"]),
                    float(item["end_hour"]),
                    int(item["employee_id"]),
                )
                for item in assignments
            )
        )

    def _evaluate_plan(self, assignments, opening_slots, employees):
        """Score, alertes et heures non couvertes pour une proposition complete."""
        self.ensure_one()
        employee_by_id = {employee.id: employee for employee in employees}
        slot_keys = {
            (int(slot["weekday"]), float(slot["start"]), float(slot["end"])): slot
            for slot in opening_slots
        }
        assigned_keys = set()
        score = 0.0
        warnings = []
        uncovered = 0.0
        hours_by_employee = {employee.id: 0.0 for employee in employees}
        planned_for_score = {employee.id: 0.0 for employee in employees}

        for row in assignments:
            key = (int(row["weekday"]), float(row["start_hour"]), float(row["end_hour"]))
            slot = slot_keys.get(key)
            if not slot:
                continue
            assigned_keys.add(key)
            employee = employee_by_id.get(row["employee_id"])
            if not employee:
                continue
            duration = float(row["end_hour"]) - float(row["start_hour"])
            score += self._score_assignment(
                employee, int(row["weekday"]), slot, planned_for_score, for_template=False
            )
            planned_for_score[employee.id] += duration
            hours_by_employee[employee.id] += duration

        for key, slot in slot_keys.items():
            if key not in assigned_keys:
                uncovered += self._shift_duration(slot)
                shift_date = self.week_start + timedelta(days=key[0])
                warnings.append(
                    _("Couverture manquante : %(date)s %(label)s (%(start)s-%(end)s).")
                    % {
                        "date": shift_date,
                        "label": slot.get("label") or "",
                        "start": slot["start"],
                        "end": slot["end"],
                    }
                )

        for employee in employees:
            done = hours_by_employee[employee.id]
            if done <= 0.001:
                continue
            cap = self._weekly_cap(employee)
            if done < cap - 1.0:
                warnings.append(
                    _("%(name)s : %(done)s h planifiees (objectif contractuel %(cap)s h).")
                    % {"name": employee.name, "done": round(done, 1), "cap": cap}
                )
            elif done > cap + 0.001:
                warnings.append(
                    _(
                        "%(name)s : %(done)s h planifiees (depasse le plafond %(cap)s h ; "
                        "avec des creneaux de %(block)s h, 3 shifts = 22,5 h est le plus proche de 24 h)."
                    )
                    % {
                        "name": employee.name,
                        "done": round(done, 1),
                        "cap": cap,
                        "block": REFUGE_SHIFT_BLOCK_HOURS,
                    }
                )

        return {
            "score": score,
            "warnings": warnings,
            "uncovered_hours": uncovered,
            "hours_by_employee": hours_by_employee,
        }

    def _serialize_alternative(self, assignments, opening_slots, employees, label, is_reference=False):
        evaluation = self._evaluate_plan(assignments, opening_slots, employees)
        return {
            "label": label,
            "is_reference": is_reference,
            "score": evaluation["score"],
            "assignments": assignments,
            "warnings": evaluation["warnings"],
            "uncovered_hours": evaluation["uncovered_hours"],
            "hours_by_employee": {
                str(employee_id): round(hours, 1)
                for employee_id, hours in evaluation["hours_by_employee"].items()
            },
        }

    def _collect_planning_alternatives(self, employees, opening_slots):
        """Genere des plannings valides par tirages aleatoires (nouveau lot a chaque clic Generer)."""
        self.ensure_one()
        slots = sorted(opening_slots, key=self._slot_sort_key)
        plans = self._search_random_plans(slots, employees)
        if not plans:
            return []

        order_rng = random.Random()
        order_rng.shuffle(plans)

        alternatives = []
        for index, assignments in enumerate(plans, start=1):
            evaluation = self._evaluate_plan(assignments, slots, employees)
            alternatives.append(
                self._serialize_alternative(
                    assignments,
                    slots,
                    employees,
                    _("Proposition %(num)s (score %(score)s)")
                    % {"num": index, "score": int(evaluation["score"])},
                    is_reference=False,
                )
            )
        return alternatives

    def _apply_planning_assignments(self, assignments):
        self.ensure_one()
        self.shift_ids.unlink()
        employee_ids = list({row["employee_id"] for row in assignments})
        employees = self.env["hr.employee"].browse(employee_ids)
        employee_map = {employee.id: employee for employee in employees}
        state = self._fresh_planning_state(employees)
        for row in sorted(assignments, key=lambda item: (item["weekday"], item["start_hour"])):
            weekday = int(row["weekday"])
            shift_date = row.get("date")
            if isinstance(shift_date, str):
                shift_date = fields.Date.from_string(shift_date.split("T")[0])
            if not shift_date:
                shift_date = self.week_start + timedelta(days=weekday)
            slot = {
                "weekday": weekday,
                "label": row.get("label") or "",
                "start": float(row["start_hour"]),
                "end": float(row["end_hour"]),
            }
            employee = employee_map[row["employee_id"]]
            self._register_slot_assignment(
                employee,
                slot,
                weekday,
                state["planned_hours"],
                state["day_hours"],
                state["last_shift_end"],
                shift_date,
            )

    def _apply_proposal_index(self, index):
        self.ensure_one()
        alternatives = self.proposal_alternatives or []
        if not alternatives:
            raise UserError(_("Aucune proposition de planning en memoire. Cliquez sur Generer."))
        index = index % len(alternatives)
        proposal = alternatives[index]
        self._apply_planning_assignments(proposal.get("assignments") or [])
        warnings = proposal.get("warnings") or []
        if isinstance(warnings, list):
            warning_text = "\n".join(str(line) for line in warnings if line) or False
        else:
            warning_text = warnings or False
        self.write(
            {
                "proposal_index": index,
                "warning_text": warning_text,
                "uncovered_hours": proposal.get("uncovered_hours") or 0.0,
                "name": f"Semaine du {self.week_start}",
            }
        )

    def _cycle_proposal(self, step=1):
        self.ensure_one()
        alternatives = self.proposal_alternatives or []
        if not alternatives:
            raise UserError(_("Generez d'abord des propositions de planning."))
        next_index = (self.proposal_index + int(step)) % len(alternatives)
        self._apply_proposal_index(next_index)

    @api.model
    def _employees_by_reference_name(self, employees):
        """Associe les noms du planning SAE aux fiches hr (y compris anciens noms)."""
        by_name = {employee.name: employee for employee in employees}
        resolved = {}
        for spec in REFUGE_REFERENCE_EMPLOYEES:
            full_name = f"{spec['first_name']} {spec['last_name']}"
            employee = by_name.get(full_name)
            if not employee:
                for legacy in spec.get("legacy_names", []):
                    employee = by_name.get(legacy)
                    if employee:
                        break
            if employee:
                resolved[full_name] = employee
                for legacy in spec.get("legacy_names", []):
                    resolved[legacy] = employee
        for employee in employees:
            resolved.setdefault(employee.name, employee)
        return resolved

    def _sort_reference_shift_specs(self, specs, employees_by_name):
        def sort_key(spec):
            employee = employees_by_name.get(spec["employee"])
            is_barman = (
                0
                if employee and "barman" in (employee.job_id.name or "").lower()
                else 1
            )
            return (int(spec["weekday"]), float(spec["start"]), is_barman, spec["employee"])

        return sorted(specs, key=sort_key)

    def _purge_non_plannable_shifts(self):
        self.ensure_one()
        orphan = self.shift_ids.filtered(lambda shift: not shift.employee_id._is_refuge_plannable())
        if orphan:
            orphan.unlink()

    def _generate_schedule(self):
        self.ensure_one()
        self._purge_non_plannable_shifts()
        employees = self.env["hr.employee"].search_refuge_plannable()
        if not employees:
            raise UserError(_("Aucun employe planifiable n'est configure (equipe Refuge)."))
        opening_slots = self._get_company_opening_slots()
        alternatives = self._collect_planning_alternatives(employees, opening_slots)
        if not alternatives:
            raise UserError(
                _(
                    "Impossible de generer un planning : verifiez les disponibilites (O/X/~), "
                    "les creneaux d'ouverture et les contraintes (24 h/sem., 10 h/jour, 11 h de repos)."
                )
            )
        self.write({"proposal_alternatives": alternatives, "proposal_index": 0})
        self._apply_proposal_index(0)

    def _get_company_opening_slots(self):
        slots = self.env.company.refuge_opening_slot_ids.sorted(key=lambda s: (int(s.weekday), s.start_hour))
        if not slots:
            raise UserError(
                _(
                    "Aucun creneau d'ouverture n'est configure sur la societe. "
                    "Renseignez-les dans Parametres > Utilisateurs & Societes > Societes > onglet Refuge."
                )
            )
        return [
            {
                "weekday": int(slot.weekday),
                "label": slot.label,
                "start": slot.start_hour,
                "end": slot.end_hour,
            }
            for slot in slots
        ]


class RefugeScheduleShift(models.Model):
    _name = "refuge.schedule.shift"
    _description = "Shift de planning Refuge"
    _order = "date, start_hour, employee_id"

    @api.model
    def validate_shift_planning(self, values, shift_id=False):
        """Retourne {ok: bool, message: str} pour l'app OWL."""
        messages = []
        employee_id = values.get("employee_id")
        week_id = values.get("week_id")
        shift_date = values.get("date")
        start_hour = float(values.get("start_hour", 0))
        end_hour = float(values.get("end_hour", 0))
        shift_id = shift_id or False

        if not employee_id or not week_id or not shift_date:
            return {"ok": False, "message": _("Employe, semaine et date sont obligatoires.")}

        if isinstance(shift_date, str):
            shift_date = fields.Date.from_string(shift_date.split("T")[0])

        duration = end_hour - start_hour
        if end_hour <= start_hour:
            messages.append(_("L'heure de fin doit etre superieure a l'heure de debut."))
        elif duration > 10.0:
            messages.append(_("Un shift ne peut pas depasser 10 heures consecutives."))

        domain = [
            ("employee_id", "=", employee_id),
            ("date", "=", shift_date),
            ("week_id", "=", week_id),
        ]
        if shift_id:
            domain.append(("id", "!=", shift_id))
        same_day = self.search(domain)
        day_total = sum(shift.end_hour - shift.start_hour for shift in same_day) + max(duration, 0)
        if day_total > 10.0 + 0.001:
            messages.append(
                _(
                    "Maximum 10 heures de travail par jour pour un employe "
                    "(total prevu : %(hours).1f h).",
                    hours=day_total,
                )
            )

        sibling_domain = [
            ("employee_id", "=", employee_id),
            ("week_id", "=", week_id),
        ]
        if shift_id:
            sibling_domain.append(("id", "!=", shift_id))
        siblings = self.search(sibling_domain)

        weekday = shift_date.weekday()
        Week = self.env["refuge.schedule.week"]
        current_start = Week._to_absolute_hours(weekday, start_hour)
        current_end = Week._to_absolute_hours(weekday, end_hour)
        for sibling in siblings:
            sibling_start = Week._to_absolute_hours(sibling.date.weekday(), sibling.start_hour)
            sibling_end = Week._to_absolute_hours(sibling.date.weekday(), sibling.end_hour)
            if not (current_end <= sibling_start or sibling_end <= current_start):
                messages.append(_("Deux shifts d'un meme employe ne peuvent pas se chevaucher."))
            if sibling_end <= current_start and current_start - sibling_end < 11.0:
                messages.append(
                    _(
                        "Repos minimal de 11 h entre deux shifts non respecte "
                        "(ecart : %(gap).1f h).",
                        gap=current_start - sibling_end,
                    )
                )
            if current_end <= sibling_start and sibling_start - current_end < 11.0:
                messages.append(
                    _(
                        "Repos minimal de 11 h entre deux shifts non respecte "
                        "(ecart : %(gap).1f h).",
                        gap=sibling_start - current_end,
                    )
                )

        message = "\n".join(messages)
        return {"ok": not messages, "message": message}

    week_id = fields.Many2one("refuge.schedule.week", required=True, ondelete="cascade")
    employee_id = fields.Many2one("hr.employee", required=True)
    date = fields.Date(required=True)
    role = fields.Char(required=True)
    start_hour = fields.Float(required=True)
    end_hour = fields.Float(required=True)
    state = fields.Selection([("proposed", "Propose"), ("confirmed", "Confirme")], default="proposed")
    duration = fields.Float(compute="_compute_duration", store=True)
    display_hours = fields.Char(compute="_compute_display_hours")
    name = fields.Char(compute="_compute_name", store=True)
    start_datetime = fields.Datetime(compute="_compute_datetimes", store=True)
    end_datetime = fields.Datetime(compute="_compute_datetimes", store=True)

    @api.constrains("start_hour", "end_hour")
    def _check_shift_hours(self):
        for shift in self:
            if shift.end_hour <= shift.start_hour:
                raise UserError(_("L'heure de fin doit etre superieure a l'heure de debut."))
            if (shift.end_hour - shift.start_hour) > 10.0:
                raise UserError(_("Un shift ne peut pas depasser 10 heures."))

    @api.constrains("week_id", "employee_id", "date", "start_hour", "end_hour")
    def _check_employee_rest_between_shifts(self):
        for shift in self:
            sibling_shifts = self.search(
                [
                    ("id", "!=", shift.id),
                    ("employee_id", "=", shift.employee_id.id),
                    ("week_id", "=", shift.week_id.id),
                ]
            )
            Week = shift.env["refuge.schedule.week"]
            current_start = Week._to_absolute_hours(shift.date.weekday(), shift.start_hour)
            current_end = Week._to_absolute_hours(shift.date.weekday(), shift.end_hour)
            for sibling in sibling_shifts:
                sibling_start = Week._to_absolute_hours(sibling.date.weekday(), sibling.start_hour)
                sibling_end = Week._to_absolute_hours(sibling.date.weekday(), sibling.end_hour)
                if not (current_end <= sibling_start or sibling_end <= current_start):
                    raise UserError(_("Deux shifts d'un meme employe ne peuvent pas se chevaucher."))
                if sibling_end <= current_start and current_start - sibling_end < 11.0:
                    raise UserError(_("Le repos minimal de 11h entre deux shifts n'est pas respecte."))
                if current_end <= sibling_start and sibling_start - current_end < 11.0:
                    raise UserError(_("Le repos minimal de 11h entre deux shifts n'est pas respecte."))

    @api.constrains("week_id", "date", "employee_id", "role")
    def _check_barman_presence_per_slot(self):
        """Couverture : 1 employe par creneau (barman ou barmaid), pas de double staffing obligatoire."""
        return

    @api.depends("start_hour", "end_hour")
    def _compute_duration(self):
        for shift in self:
            shift.duration = shift.end_hour - shift.start_hour

    @api.depends("start_hour", "end_hour")
    def _compute_display_hours(self):
        for shift in self:
            shift.display_hours = f"{self._float_to_hour(shift.start_hour)} - {self._float_to_hour(shift.end_hour)}"

    @api.depends("employee_id", "role", "display_hours", "date")
    def _compute_name(self):
        for shift in self:
            employee = shift.employee_id.name or _("Sans employe")
            role = shift.role or _("Equipe")
            shift.name = f"{employee} - {role} ({shift.display_hours})"

    @api.depends("date", "start_hour", "end_hour")
    def _compute_datetimes(self):
        for shift in self:
            if not shift.date:
                shift.start_datetime = False
                shift.end_datetime = False
                continue
            start_hour = int(shift.start_hour) % 24
            start_minutes = int(round((shift.start_hour % 1) * 60))
            end_hour = int(shift.end_hour) % 24
            end_minutes = int(round((shift.end_hour % 1) * 60))
            start_dt = fields.Datetime.from_string(f"{shift.date} {start_hour:02d}:{start_minutes:02d}:00")
            end_dt = fields.Datetime.from_string(f"{shift.date} {end_hour:02d}:{end_minutes:02d}:00")
            if shift.end_hour >= 24.0:
                end_dt = end_dt + timedelta(days=1)
            shift.start_datetime = start_dt
            shift.end_datetime = end_dt

    def _float_to_hour(self, value):
        hour = int(value) % 24
        minutes = int(round((value % 1) * 60))
        return time(hour=hour, minute=minutes).strftime("%H:%M")
