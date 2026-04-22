from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    refuge_opening_hours = fields.Char("Horaires d'ouverture du refuge")
    refuge_opening_slot_ids = fields.One2many(
        "refuge.company.opening.slot",
        "company_id",
        string="Creneaux d'ouverture",
    )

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
            slot.display_hours = f"{slot._to_hour(slot.start_hour)}-{slot._to_hour(slot.end_hour)}"

    def _to_hour(self, value):
        hour = int(value) % 24
        minutes = int(round((value % 1) * 60))
        return f"{hour:02d}:{minutes:02d}"
