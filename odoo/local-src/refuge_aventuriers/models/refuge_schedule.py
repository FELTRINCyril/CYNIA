from datetime import time, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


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

    @api.model
    def _current_monday(self):
        today = fields.Date.today()
        return today - timedelta(days=today.weekday())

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
            shift_date = self.week_start + timedelta(days=int(line.weekday))
            Shift.create(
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

    def action_generate_proposal(self):
        for week in self:
            week._generate_schedule()

    def action_validate(self):
        self.write({"state": "validated"})

    def action_reset_draft(self):
        self.shift_ids.unlink()
        self.write({"state": "draft", "warning_text": False, "uncovered_hours": 0.0})

    def action_open_week_calendar(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Calendrier des shifts"),
            "res_model": "refuge.schedule.shift",
            "view_mode": "calendar,tree,form",
            "domain": [("week_id", "=", self.id)],
            "context": {
                "default_week_id": self.id,
            },
            "target": "current",
        }

    def _generate_schedule(self):
        self.ensure_one()
        employees = self.env["hr.employee"].search([], order="name")
        if not employees:
            raise UserError(_("Aucun employe n'est configure."))
        opening_slots = self._get_company_opening_slots()
        self.shift_ids.unlink()
        planned_hours = {employee.id: 0.0 for employee in employees}
        day_hours = {}
        last_shift_end = {}
        warnings = []
        total_needed = sum(slot["end"] - slot["start"] for slot in opening_slots)
        total_capacity = sum(employees.mapped("refuge_weekly_hours"))
        if total_capacity < total_needed:
            warnings.append(
                _(
                    "La couverture complete est mathematiquement impossible : %(needed)s h d'ouverture pour %(capacity)s h contractuelles.",
                    needed=total_needed,
                    capacity=total_capacity,
                )
            )

        uncovered = 0.0
        for slot in opening_slots:
            weekday = slot["weekday"]
            shift_date = self.week_start + timedelta(days=weekday)
            assigned = self._pick_employee_for_shift(
                employees,
                weekday,
                slot,
                planned_hours,
                day_hours,
                last_shift_end,
                shift_date,
            )
            if not assigned:
                uncovered += slot["end"] - slot["start"]
                warnings.append(f"Aucun employe eligible pour {shift_date} ({slot['label']}).")
                continue
            employee = assigned["employee"]
            duration = slot["end"] - slot["start"]
            self.env["refuge.schedule.shift"].create(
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

        for employee in employees:
            if planned_hours[employee.id] < employee.refuge_weekly_hours:
                warnings.append(
                    _(
                        "%(employee)s reste sous son volume contractuel (%(done)s h / %(expected)s h).",
                        employee=employee.name,
                        done=planned_hours[employee.id],
                        expected=employee.refuge_weekly_hours,
                    )
                )

        self.write(
            {
                "warning_text": "\n".join(warnings) if warnings else _("Planning genere sans alerte."),
                "uncovered_hours": uncovered,
                "name": f"Semaine du {self.week_start}",
            }
        )

    def _pick_employee_for_shift(
        self,
        employees,
        weekday,
        shift,
        planned_hours,
        day_hours,
        last_shift_end,
        shift_date,
        skip_weekly_cap=False,
        for_template=False,
        barstaff_only=False,
    ):
        candidates = []
        barman_candidates = []
        for employee in employees:
            if barstaff_only and "barman" in (employee.job_id.name or "").lower():
                continue
            duration = shift["end"] - shift["start"]
            if (
                not skip_weekly_cap
                and planned_hours[employee.id] + duration > (employee.refuge_weekly_hours or 20.0)
            ):
                continue
            if day_hours.get((employee.id, shift_date), 0.0) + duration > 10.0:
                continue
            previous_end = last_shift_end.get(employee.id)
            absolute_start = self._to_absolute_hours(weekday, shift["start"])
            if previous_end is not None and absolute_start - previous_end < 11.0:
                continue
            availability = self.env["refuge.employee.availability"].search(
                [("employee_id", "=", employee.id), ("weekday", "=", str(weekday))],
                limit=1,
            )
            if (
                not for_template
                and availability
                and availability.availability == "unavailable"
            ):
                continue
            score = 0
            if availability:
                if availability.availability == "available":
                    score += 20
                elif availability.availability == "on_request":
                    score += 5
                pref_start = availability.preferred_start if availability.preferred_start is not False else 10.0
                pref_end = availability.preferred_end or shift["end"]
                overlap_start = max(pref_start, shift["start"])
                overlap_end = min(pref_end, shift["end"])
                if overlap_end > overlap_start + 0.001:
                    overlap_ratio = (overlap_end - overlap_start) / max(shift["end"] - shift["start"], 0.001)
                    score += int(15 * min(1.0, overlap_ratio))
                elif availability.availability == "on_request":
                    score += 3
            score += max(0, 20 - planned_hours[employee.id])
            is_barman = "barman" in (employee.job_id.name or "").lower()
            if is_barman and not barstaff_only:
                score += 5
                barman_candidates.append({"employee": employee, "score": score})
            candidates.append({"employee": employee, "score": score})
        if barstaff_only:
            scoped_candidates = candidates
        else:
            scoped_candidates = barman_candidates or candidates
        if not scoped_candidates:
            return None
        return sorted(scoped_candidates, key=lambda item: (-item["score"], item["employee"].name))[0]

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

    def _to_absolute_hours(self, weekday, hour_value):
        return weekday * 24.0 + hour_value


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
        current_start = weekday * 24.0 + start_hour
        current_end = weekday * 24.0 + end_hour
        for sibling in siblings:
            sibling_start = sibling._to_absolute_hours(sibling.date.weekday(), sibling.start_hour)
            sibling_end = sibling._to_absolute_hours(sibling.date.weekday(), sibling.end_hour)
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
            current_start = shift._to_absolute_hours(shift.date.weekday(), shift.start_hour)
            current_end = shift._to_absolute_hours(shift.date.weekday(), shift.end_hour)
            for sibling in sibling_shifts:
                sibling_start = sibling._to_absolute_hours(sibling.date.weekday(), sibling.start_hour)
                sibling_end = sibling._to_absolute_hours(sibling.date.weekday(), sibling.end_hour)
                # Overlap protection.
                if not (current_end <= sibling_start or sibling_end <= current_start):
                    raise UserError(_("Deux shifts d'un meme employe ne peuvent pas se chevaucher."))
                # Legal rest time.
                if sibling_end <= current_start and current_start - sibling_end < 11.0:
                    raise UserError(_("Le repos minimal de 11h entre deux shifts n'est pas respecte."))
                if current_end <= sibling_start and sibling_start - current_end < 11.0:
                    raise UserError(_("Le repos minimal de 11h entre deux shifts n'est pas respecte."))

    @api.constrains("week_id", "date", "employee_id", "role")
    def _check_barman_presence_per_slot(self):
        for shift in self:
            if not shift.week_id or not shift.date:
                continue
            weekday = str(shift.date.weekday())
            opening_slot = self.env.company.refuge_opening_slot_ids.filtered(
                lambda slot: slot.weekday == weekday
                and abs(slot.start_hour - shift.start_hour) < 0.001
                and abs(slot.end_hour - shift.end_hour) < 0.001
            )[:1]
            if not opening_slot:
                continue
            slot_shifts = self.search(
                [
                    ("week_id", "=", shift.week_id.id),
                    ("date", "=", shift.date),
                    ("start_hour", "=", shift.start_hour),
                    ("end_hour", "=", shift.end_hour),
                ]
            )
            has_barman = any("barman" in (line.role or "").lower() for line in slot_shifts)
            if not has_barman:
                raise UserError(
                    _(
                        "Chaque creneau d'ouverture doit contenir au moins un barman. "
                        "Ajustez le role ou l'affectation du shift."
                    )
                )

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

    def _to_absolute_hours(self, weekday, hour_value):
        return weekday * 24.0 + hour_value
