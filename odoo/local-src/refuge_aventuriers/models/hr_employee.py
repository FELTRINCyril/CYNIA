from odoo import api, fields, models

from .refuge_company_opening import RefugeCompanyOpeningDay
from .refuge_reference_data import refuge_reference_employee_names


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    refuge_contract_type = fields.Char("Type de contrat")
    refuge_hire_date = fields.Date("Date d'embauche")
    refuge_weekly_hours = fields.Float("Heures contractuelles / semaine", default=24.0)
    refuge_preferred_start = fields.Float("Debut prefere", default=10.0)
    refuge_preferred_end = fields.Float(
        "Fin preferee",
        default=18.0,
        help="Heure de fin au format 24 h. Pour une fin apres minuit (ex. 01:00), saisissez 01:00 et cochez Fin le lendemain.",
    )
    refuge_preferred_ends_next_day = fields.Boolean(
        "Fin le lendemain",
        default=False,
        help="A cocher si l'heure de fin est le matin du jour suivant (ex. 01:00 apres un service soir).",
    )
    refuge_preferred_hours = fields.Char(
        "Horaires preferes",
        compute="_compute_refuge_preferred_hours",
        store=True,
    )
    refuge_first_name = fields.Char("Prenom")
    refuge_last_name = fields.Char("Nom")
    refuge_email = fields.Char("Email professionnel")
    refuge_availability_ids = fields.One2many("refuge.employee.availability", "employee_id", string="Disponibilites")

    @api.model
    def _refuge_reference_names(self):
        return refuge_reference_employee_names()

    def _is_refuge_plannable(self):
        """Uniquement les 4 employes metier du Refuge, pas les comptes admin Odoo."""
        self.ensure_one()
        name = (self.name or "").strip()
        if name in self._refuge_reference_names():
            return True
        if self.refuge_hire_date and self.refuge_contract_type:
            return True
        return False

    @api.model
    def _refuge_plannable_domain(self):
        names = list(self._refuge_reference_names())
        return [
            "|",
            "&",
            ("refuge_hire_date", "!=", False),
            ("refuge_contract_type", "!=", False),
            ("name", "in", names),
        ]

    @api.model
    def search_refuge_plannable(self, extra_domain=None, order="name"):
        domain = self._refuge_plannable_domain()
        if extra_domain:
            domain = ["&"] + domain + list(extra_domain)
        return self.search(domain, order=order).filtered(lambda employee: employee._is_refuge_plannable())

    def _refuge_full_name(self, first_name=None, last_name=None):
        self.ensure_one()
        first = (first_name if first_name is not None else self.refuge_first_name or "").strip()
        last = (last_name if last_name is not None else self.refuge_last_name or "").strip()
        return " ".join(part for part in (first, last) if part).strip()

    def _preferred_end_slot_hour(self):
        self.ensure_one()
        return RefugeCompanyOpeningDay._clock_to_slot_hour(
            self.refuge_preferred_end or 0.0,
            self.refuge_preferred_ends_next_day,
        )

    @staticmethod
    def _format_hour_label(hour_value):
        hour = int(hour_value) % 24
        minutes = int(round((hour_value % 1) * 60))
        if minutes >= 60:
            hour = (hour + 1) % 24
            minutes = 0
        return f"{hour:02d}:{minutes:02d}"

    @api.depends(
        "refuge_preferred_start",
        "refuge_preferred_end",
        "refuge_preferred_ends_next_day",
    )
    def _compute_refuge_preferred_hours(self):
        for employee in self:
            start = employee.refuge_preferred_start
            end_clock = RefugeCompanyOpeningDay._slot_to_clock_hour(employee._preferred_end_slot_hour())
            if start in (False, None) and end_clock in (False, None):
                employee.refuge_preferred_hours = False
                continue
            start_label = employee._format_hour_label(start if start not in (False, None) else 10.0)
            end_label = employee._format_hour_label(end_clock if end_clock not in (False, None) else 18.0)
            suffix = " (lend.)" if employee.refuge_preferred_ends_next_day else ""
            employee.refuge_preferred_hours = f"{start_label}–{end_label}{suffix}"

    @api.onchange("refuge_preferred_ends_next_day", "refuge_preferred_end")
    def _onchange_refuge_preferred_end_next_day(self):
        if self.refuge_preferred_ends_next_day and self.refuge_preferred_end >= 12:
            self.refuge_preferred_end = max(self.refuge_preferred_end - 24, 0.5)

    def _sync_availability_preferred_window(self):
        for employee in self:
            slot_end = employee._preferred_end_slot_hour()
            employee.refuge_availability_ids.write(
                {
                    "preferred_start": employee.refuge_preferred_start or 10.0,
                    "preferred_end": slot_end,
                    "preferred_ends_next_day": employee.refuge_preferred_ends_next_day,
                }
            )

    def write(self, vals):
        if ("refuge_first_name" in vals or "refuge_last_name" in vals) and len(self) == 1:
            full_name = self._refuge_full_name(
                vals.get("refuge_first_name"),
                vals.get("refuge_last_name"),
            )
            if full_name:
                vals = dict(vals, name=full_name)
        result = super().write(vals)
        if any(
            key in vals
            for key in (
                "refuge_preferred_start",
                "refuge_preferred_end",
                "refuge_preferred_ends_next_day",
            )
        ):
            self._sync_availability_preferred_window()
        return result


class RefugeEmployeeAvailability(models.Model):
    _name = "refuge.employee.availability"
    _description = "Disponibilite hebdomadaire employe"
    _order = "employee_id, weekday"

    employee_id = fields.Many2one("hr.employee", required=True, ondelete="cascade")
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
    availability = fields.Selection(
        [
            ("available", "Disponible"),
            ("on_request", "Sur demande"),
            ("unavailable", "Indisponible"),
        ],
        required=True,
        default="available",
    )
    preferred_start = fields.Float("Debut prefere", default=10.0)
    preferred_end = fields.Float(
        "Fin preferee",
        default=18.0,
        help="Repere technique : peut depasser 24 (ex. 25 = 01:00 le lendemain).",
    )
    preferred_ends_next_day = fields.Boolean(
        "Fin le lendemain",
        default=False,
        help="Cochez si la fin preferee est apres minuit (ex. 01:00).",
    )
    note = fields.Char("Note")

    _sql_constraints = [
        ("refuge_employee_weekday_unique", "unique(employee_id, weekday)", "Une disponibilite existe deja pour ce jour."),
    ]

    @api.onchange("preferred_ends_next_day", "preferred_end")
    def _onchange_preferred_end_next_day(self):
        if self.preferred_ends_next_day and self.preferred_end >= 12:
            self.preferred_end = max(self.preferred_end - 24, 0.5)

    def _preferred_end_slot_hour(self):
        self.ensure_one()
        return RefugeCompanyOpeningDay._clock_to_slot_hour(
            self.preferred_end or 0.0,
            self.preferred_ends_next_day,
        )
