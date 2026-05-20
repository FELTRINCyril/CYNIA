from datetime import date, timedelta

from odoo import _, api, fields, models

from .refuge_reference_data import REFUGE_DEFAULT_TEMPLATE_SHIFTS, REFUGE_OPTIMAL_WEEK_SHIFTS
from .refuge_schedule import REFUGE_DEFAULT_WEEKLY_HOURS

TEMPLATE_REFERENCE_MONDAY = date(2024, 1, 1)


class ResCompany(models.Model):
    _inherit = "res.company"

    refuge_opening_hours = fields.Char("Horaires d'ouverture du refuge")
    refuge_opening_day_ids = fields.One2many(
        "refuge.company.opening.day",
        "company_id",
        string="Grille d'ouverture",
    )
    refuge_opening_slot_ids = fields.One2many(
        "refuge.company.opening.slot",
        "company_id",
        string="Creneaux d'ouverture (technique)",
    )
    refuge_schedule_template_shift_ids = fields.One2many(
        "refuge.schedule.template.shift",
        "company_id",
        string="Emploi du temps type",
    )

    def _get_opening_slot_dicts(self):
        self.ensure_one()
        return [
            {
                "weekday": int(slot.weekday),
                "label": slot.label,
                "start": slot.start_hour,
                "end": slot.end_hour,
            }
            for slot in self.refuge_opening_slot_ids.sorted(key=lambda item: (int(item.weekday), item.start_hour))
        ]

    def _create_template_shift_line(self, Template, company, weekday, slot, employee, planned_hours, day_hours, last_shift_end, Week, shift_date):
        duration = slot["end"] - slot["start"]
        Template.create(
            {
                "company_id": company.id,
                "weekday": str(weekday),
                "employee_id": employee.id,
                "role": employee.job_id.name or "Equipe",
                "start_hour": slot["start"],
                "end_hour": slot["end"],
            }
        )
        planned_hours[employee.id] += duration
        day_hours[(employee.id, shift_date)] = day_hours.get((employee.id, shift_date), 0.0) + duration
        last_shift_end[employee.id] = Week._to_absolute_hours(weekday, slot["end"])  # noqa: SLF001

    def _is_barman_employee(self, employee):
        return "barman" in (employee.job_id.name or "").lower()

    def _template_can_assign(
        self, employee, weekday, slot, planned_hours, day_hours, last_shift_end, Week, shift_date
    ):
        duration = slot["end"] - slot["start"]
        weekly_cap = employee.refuge_weekly_hours or REFUGE_DEFAULT_WEEKLY_HOURS
        if planned_hours[employee.id] + duration > weekly_cap + 0.001:
            return False
        if day_hours.get((employee.id, shift_date), 0.0) + duration > 10.0 + 0.001:
            return False
        previous_end = last_shift_end.get(employee.id)
        absolute_start = Week._to_absolute_hours(weekday, slot["start"])  # noqa: SLF001
        if previous_end is not None and absolute_start - previous_end < 11.0:
            return False
        availability = self.env["refuge.employee.availability"].search(
            [("employee_id", "=", employee.id), ("weekday", "=", str(weekday))],
            limit=1,
        )
        if availability and availability.availability == "unavailable":
            return False
        return True

    def _apply_validated_reference_template(
        self, company, Template, employees_by_name, planned_hours, day_hours, last_shift_end, Week
    ):
        covered_slots = set()
        sorted_specs = sorted(
            REFUGE_DEFAULT_TEMPLATE_SHIFTS,
            key=lambda spec: (
                int(spec["weekday"]),
                spec["start"],
                0 if self._is_barman_employee(employees_by_name.get(spec["employee"]) or self.env["hr.employee"])
                else 1,
            ),
        )
        for spec in sorted_specs:
            employee = employees_by_name.get(spec["employee"])
            if not employee:
                continue
            weekday = int(spec["weekday"])
            shift_date = TEMPLATE_REFERENCE_MONDAY + timedelta(days=weekday)
            slot = {
                "weekday": weekday,
                "label": "Soir" if spec["start"] >= 17.0 else "Jour",
                "start": spec["start"],
                "end": spec["end"],
            }
            if not self._template_can_assign(
                employee, weekday, slot, planned_hours, day_hours, last_shift_end, Week, shift_date
            ):
                continue
            if not self._is_barman_employee(employee):
                existing_lines = Template.search(
                    [
                        ("company_id", "=", company.id),
                        ("weekday", "=", str(weekday)),
                        ("start_hour", "=", spec["start"]),
                        ("end_hour", "=", spec["end"]),
                    ]
                )
                if not any(self._is_barman_employee(line.employee_id) for line in existing_lines):
                    continue
            self._create_template_shift_line(
                Template,
                company,
                weekday,
                slot,
                employee,
                planned_hours,
                day_hours,
                last_shift_end,
                Week,
                shift_date,
            )
            covered_slots.add((weekday, spec["start"], spec["end"]))

        return covered_slots

    def generate_schedule_template_from_preferences(self):
        """Construit l'emploi du temps type : 1 employe par creneau d'ouverture.

        - Respect des disponibilites et preferences
        - Max 24 h/semaine, 10 h/jour, 11 h de repos entre shifts
        """
        Week = self.env["refuge.schedule.week"].sudo()
        Template = self.env["refuge.schedule.template.shift"].sudo().with_context(refuge_skip_template_sync=True)
        for company in self:
            company.refuge_schedule_template_shift_ids.unlink()
            employees = self.env["hr.employee"].sudo().search_refuge_plannable()
            opening_slots = company._get_opening_slot_dicts()
            if not employees or not opening_slots:
                continue

            planned_hours = {employee.id: 0.0 for employee in employees}
            day_hours = {}
            last_shift_end = {}
            covered_slots = set()

            WeekModel = self.env["refuge.schedule.week"]
            employees_by_name = WeekModel._employees_by_reference_name(employees)
            sorted_specs = WeekModel._sort_reference_shift_specs(
                REFUGE_OPTIMAL_WEEK_SHIFTS, employees_by_name
            )
            for spec in sorted_specs:
                employee = employees_by_name.get(spec["employee"])
                if not employee:
                    continue
                weekday = int(spec["weekday"])
                shift_date = TEMPLATE_REFERENCE_MONDAY + timedelta(days=weekday)
                slot = {
                    "weekday": weekday,
                    "label": "Soir" if float(spec["start"]) >= 17.0 else "Jour",
                    "start": float(spec["start"]),
                    "end": float(spec["end"]),
                }
                if not self._template_can_assign(
                    employee,
                    weekday,
                    slot,
                    planned_hours,
                    day_hours,
                    last_shift_end,
                    Week,
                    shift_date,
                ):
                    continue
                self._create_template_shift_line(
                    Template,
                    company,
                    weekday,
                    slot,
                    employee,
                    planned_hours,
                    day_hours,
                    last_shift_end,
                    Week,
                    shift_date,
                )
            company._apply_template_to_open_weeks()
        return True

    def save_template_from_week_shifts(self, week):
        """Copie les creneaux d'une semaine vers l'emploi du temps type."""
        self.ensure_one()
        week.ensure_one()
        Template = self.env["refuge.schedule.template.shift"].sudo().with_context(
            refuge_skip_template_sync=True
        )
        self.refuge_schedule_template_shift_ids.unlink()
        for shift in week.shift_ids.sorted(
            key=lambda line: (line.date, line.start_hour, line.employee_id.name or "")
        ):
            if not shift.date:
                continue
            Template.create(
                {
                    "company_id": self.id,
                    "weekday": str(shift.date.weekday()),
                    "employee_id": shift.employee_id.id,
                    "role": shift.role or shift.employee_id.job_id.name or "Equipe",
                    "start_hour": shift.start_hour,
                    "end_hour": shift.end_hour,
                }
            )
        return True

    def _apply_template_to_open_weeks(self):
        if self.env.context.get("refuge_skip_week_template_sync"):
            return
        Week = self.env["refuge.schedule.week"].sudo()
        monday = Week._current_monday()
        for company in self:
            weeks = Week.search(
                [
                    ("customized", "=", False),
                    ("week_start", ">=", monday),
                ]
            )
            for week in weeks:
                week._apply_company_template(company)

    def _sync_opening_slots_from_days(self):
        Slot = self.env["refuge.company.opening.slot"].sudo()
        for company in self:
            company.refuge_opening_slot_ids.unlink()
            for day in company.refuge_opening_day_ids.sorted(key=lambda item: int(item.weekday)):
                if day.is_closed:
                    continue
                if day.day_enabled:
                    Slot.create(
                        {
                            "company_id": company.id,
                            "weekday": day.weekday,
                            "label": "Jour",
                            "start_hour": day.day_start_hour,
                            "end_hour": day.day_end_hour,
                        }
                    )
                if day.evening_enabled:
                    Slot.create(
                        {
                            "company_id": company.id,
                            "weekday": day.weekday,
                            "label": "Soir",
                            "start_hour": day.evening_start_hour,
                            "end_hour": day._evening_end_slot_hour(),
                        }
                    )
            company.refuge_opening_hours = company._format_refuge_opening_hours()

    @api.model
    def _ensure_opening_day_grid(self):
        Day = self.env["refuge.company.opening.day"].sudo().with_context(refuge_skip_opening_sync=True)
        for company in self.sudo().search([]):
            existing = {day.weekday: day for day in company.refuge_opening_day_ids}
            for weekday in [str(value) for value in range(7)]:
                if weekday in existing:
                    continue
                Day.create(
                    {
                        "company_id": company.id,
                        "weekday": weekday,
                        "is_closed": weekday == "0",
                        "day_enabled": weekday != "0",
                        "day_start_hour": 10.0,
                        "day_end_hour": 17.5,
                        "evening_enabled": weekday != "0",
                        "evening_start_hour": 17.5,
                        "evening_end_hour": 1.0,
                        "evening_ends_next_day": True,
                    }
                )
            company._sync_opening_slots_from_days()

    @api.onchange("refuge_opening_slot_ids")
    def _onchange_refuge_opening_slot_ids(self):
        for company in self:
            company.refuge_opening_hours = company._format_refuge_opening_hours()

    def _format_refuge_opening_hours(self):
        self.ensure_one()
        weekday_labels = {
            "0": "Lun",
            "1": "Mar",
            "2": "Mer",
            "3": "Jeu",
            "4": "Ven",
            "5": "Sam",
            "6": "Dim",
        }
        parts = []
        slots = self.refuge_opening_slot_ids.sorted(key=lambda s: (int(s.weekday), s.start_hour))
        for slot in slots:
            parts.append(
                f"{weekday_labels.get(slot.weekday, slot.weekday)} {slot.display_hours}"
            )
        return " | ".join(parts)


class RefugeCompanyOpeningSlot(models.Model):
    _name = "refuge.company.opening.slot"
    _description = "Creneau d'ouverture du Refuge"
    _order = "weekday, start_hour, id"

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade")
    weekday = fields.Selection(
        [
            ("0", "Lundi"),
            ("1", "Mardi"),
            ("2", "Mercredi"),
            ("3", "Jeudi"),
            ("4", "Vendredi"),
            ("5", "Samedi"),
            ("6", "Dimanche"),
        ],
        required=True,
    )
    label = fields.Char("Libelle", required=True, default="Service")
    start_hour = fields.Float("Debut", required=True, default=10.0)
    end_hour = fields.Float("Fin", required=True, default=17.5)
    display_hours = fields.Char(compute="_compute_display_hours")

    @api.depends("start_hour", "end_hour")
    def _compute_display_hours(self):
        for slot in self:
            slot.display_hours = slot._format_slot_range(slot.start_hour, slot.end_hour)

    def _to_hour(self, value):
        hour = int(value) % 24
        minutes = int(round((value % 1) * 60))
        if minutes >= 60:
            hour = (hour + 1) % 24
            minutes = 0
        return f"{hour:02d}:{minutes:02d}"

    def _format_slot_range(self, start, end):
        start_label = self._to_hour(start)
        end_label = self._to_hour(end)
        if end > 24:
            return f"{start_label}-{end_label} (lend.)"
        return f"{start_label}-{end_label}"
