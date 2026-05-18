from datetime import date, timedelta

from odoo import _, api, fields, models

# Lundi de reference pour afficher le modele dans un calendrier Odoo.
REFERENCE_MONDAY = date(2024, 1, 1)


class RefugeScheduleTemplateShift(models.Model):
    _name = "refuge.schedule.template.shift"
    _description = "Creneau modele emploi du temps hebdomadaire"
    _order = "weekday, start_hour, employee_id"

    company_id = fields.Many2one(
        "res.company",
        required=True,
        ondelete="cascade",
        default=lambda self: self.env.company,
    )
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
    employee_id = fields.Many2one("hr.employee", required=True)
    role = fields.Char(required=True, default="Equipe")
    start_hour = fields.Float(required=True, default=10.0)
    end_hour = fields.Float(required=True, default=17.5)
    name = fields.Char(compute="_compute_name", store=True)
    calendar_date = fields.Date(compute="_compute_calendar_date", store=True)
    start_datetime = fields.Datetime(compute="_compute_datetimes", store=True)
    end_datetime = fields.Datetime(compute="_compute_datetimes", store=True)

    @api.depends("weekday")
    def _compute_calendar_date(self):
        for record in self:
            record.calendar_date = REFERENCE_MONDAY + timedelta(days=int(record.weekday or 0))

    @api.depends("employee_id", "role", "start_hour", "end_hour", "calendar_date")
    def _compute_name(self):
        for record in self:
            employee = record.employee_id.name or _("Employe")
            role = record.role or _("Equipe")
            record.name = f"{employee} - {role}"

    @api.depends("calendar_date", "start_hour", "end_hour")
    def _compute_datetimes(self):
        for record in self:
            if not record.calendar_date:
                record.start_datetime = False
                record.end_datetime = False
                continue
            start_hour = int(record.start_hour) % 24
            start_minutes = int(round((record.start_hour % 1) * 60))
            end_hour = int(record.end_hour) % 24
            end_minutes = int(round((record.end_hour % 1) * 60))
            start_dt = fields.Datetime.from_string(
                f"{record.calendar_date} {start_hour:02d}:{start_minutes:02d}:00"
            )
            end_dt = fields.Datetime.from_string(
                f"{record.calendar_date} {end_hour:02d}:{end_minutes:02d}:00"
            )
            if record.end_hour >= 24.0:
                end_dt = end_dt + timedelta(days=1)
            record.start_datetime = start_dt
            record.end_datetime = end_dt

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if not self.env.context.get("refuge_skip_template_sync"):
            records._sync_open_weeks()
        return records

    def write(self, vals):
        result = super().write(vals)
        if not self.env.context.get("refuge_skip_template_sync"):
            self._sync_open_weeks()
        return result

    def unlink(self):
        companies = self.mapped("company_id")
        result = super().unlink()
        companies._apply_template_to_open_weeks()
        return result

    def _sync_open_weeks(self):
        self.mapped("company_id")._apply_template_to_open_weeks()
