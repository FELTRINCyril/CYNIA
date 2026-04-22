from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    refuge_contract_type = fields.Char("Type de contrat")
    refuge_hire_date = fields.Date("Date d'embauche")
    refuge_weekly_hours = fields.Float("Heures contractuelles / semaine", default=20.0)
    refuge_preferred_hours = fields.Char("Horaires preferes")
    refuge_email = fields.Char("Email professionnel")
    refuge_availability_ids = fields.One2many("refuge.employee.availability", "employee_id", string="Disponibilites")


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
    preferred_start = fields.Float("Debut prefere")
    preferred_end = fields.Float("Fin preferee")
    note = fields.Char("Note")

    _sql_constraints = [
        ("refuge_employee_weekday_unique", "unique(employee_id, weekday)", "Une disponibilite existe deja pour ce jour."),
    ]
