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
    warning_text = fields.Text("Alertes")
    shift_ids = fields.One2many("refuge.schedule.shift", "week_id")
    uncovered_hours = fields.Float("Heures non couvertes", readonly=True)

    def action_generate_proposal(self):
        for week in self:
            week._generate_schedule()

    def action_validate(self):
        self.write({"state": "validated"})

    def action_reset_draft(self):
        self.shift_ids.unlink()
        self.write({"state": "draft", "warning_text": False, "uncovered_hours": 0.0})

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
    ):
        candidates = []
        for employee in employees:
            duration = shift["end"] - shift["start"]
            if planned_hours[employee.id] + duration > (employee.refuge_weekly_hours or 20.0):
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
            if availability and availability.availability == "unavailable":
                continue
            score = 0
            if availability:
                if availability.availability == "available":
                    score += 20
                elif availability.availability == "on_request":
                    score += 5
                if availability.preferred_start <= shift["start"] and (
                    not availability.preferred_end or availability.preferred_end >= min(24.0, shift["end"])
                ):
                    score += 10
            score += max(0, 20 - planned_hours[employee.id])
            if "barman" in (employee.job_id.name or "").lower():
                score += 5
            candidates.append({"employee": employee, "score": score})
        if not candidates:
            return None
        return sorted(candidates, key=lambda item: (-item["score"], item["employee"].name))[0]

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

    week_id = fields.Many2one("refuge.schedule.week", required=True, ondelete="cascade")
    employee_id = fields.Many2one("hr.employee", required=True)
    date = fields.Date(required=True)
    role = fields.Char(required=True)
    start_hour = fields.Float(required=True)
    end_hour = fields.Float(required=True)
    state = fields.Selection([("proposed", "Propose"), ("confirmed", "Confirme")], default="proposed")
    duration = fields.Float(compute="_compute_duration", store=True)
    display_hours = fields.Char(compute="_compute_display_hours")

    @api.depends("start_hour", "end_hour")
    def _compute_duration(self):
        for shift in self:
            shift.duration = shift.end_hour - shift.start_hour

    @api.depends("start_hour", "end_hour")
    def _compute_display_hours(self):
        for shift in self:
            shift.display_hours = f"{self._float_to_hour(shift.start_hour)} - {self._float_to_hour(shift.end_hour)}"

    def _float_to_hour(self, value):
        hour = int(value) % 24
        minutes = int(round((value % 1) * 60))
        return time(hour=hour, minute=minutes).strftime("%H:%M")
