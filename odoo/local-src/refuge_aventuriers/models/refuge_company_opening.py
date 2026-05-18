from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class RefugeCompanyOpeningDay(models.Model):
    _name = "refuge.company.opening.day"
    _description = "Grille d'ouverture hebdomadaire du Refuge"
    _order = "weekday, id"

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
    is_closed = fields.Boolean("Ferme", default=False)
    day_enabled = fields.Boolean("Service jour", default=True)
    day_start_hour = fields.Float("Debut jour", default=10.0)
    day_end_hour = fields.Float("Fin jour", default=17.5)
    evening_enabled = fields.Boolean("Service soir", default=True)
    evening_start_hour = fields.Float("Debut soir", default=17.5)
    evening_end_hour = fields.Float("Fin soir", default=1.0)
    evening_ends_next_day = fields.Boolean(
        "Fin du soir le lendemain",
        default=True,
        help="Cochez si la fermeture est apres minuit (ex. 01:00 = 1 h du matin du jour suivant).",
    )

    @api.onchange("is_closed")
    def _onchange_is_closed(self):
        if self.is_closed:
            self.day_enabled = False
            self.evening_enabled = False

    @api.onchange("evening_ends_next_day", "evening_end_hour")
    def _onchange_evening_ends_next_day(self):
        if self.evening_ends_next_day and self.evening_end_hour >= 24:
            self.evening_end_hour = max(self.evening_end_hour - 24, 0.5)

    _sql_constraints = [
        (
            "refuge_opening_day_company_weekday_unique",
            "unique(company_id, weekday)",
            "Un seul enregistrement par jour pour chaque societe.",
        ),
    ]

    @staticmethod
    def _clock_to_slot_hour(value, ends_next_day=False):
        """Convertit une heure murale (0-24) vers le repere calendrier (peut depasser 24)."""
        hour = float(value)
        if ends_next_day and hour < 12:
            return hour + 24.0
        return hour

    @staticmethod
    def _slot_to_clock_hour(value):
        """Convertit le repere calendrier vers une heure murale affichable."""
        hour = float(value)
        if hour > 24:
            return hour - 24.0
        return hour

    def _evening_end_slot_hour(self):
        self.ensure_one()
        return self._clock_to_slot_hour(self.evening_end_hour, self.evening_ends_next_day)

    @api.constrains(
        "is_closed",
        "day_enabled",
        "day_start_hour",
        "day_end_hour",
        "evening_enabled",
        "evening_start_hour",
        "evening_end_hour",
        "evening_ends_next_day",
    )
    def _check_opening_hours(self):
        for record in self:
            if record.is_closed:
                continue
            if not record.day_enabled and not record.evening_enabled:
                raise ValidationError(_("Activez au moins le service jour ou soir pour un jour ouvert."))

            if record.day_enabled:
                if not (0 <= record.day_start_hour < 24):
                    raise ValidationError(_("Le debut du service jour doit etre entre 00:00 et 23:30."))
                if not (0 < record.day_end_hour <= 24):
                    raise ValidationError(_("La fin du service jour doit etre entre 00:30 et 24:00."))
                if record.day_end_hour <= record.day_start_hour:
                    raise ValidationError(_("La fin du service jour doit etre apres le debut."))

            if record.evening_enabled:
                if not (0 <= record.evening_start_hour < 24):
                    raise ValidationError(_("Le debut du service soir doit etre entre 00:00 et 23:30."))
                if record.evening_ends_next_day:
                    if not (0 < record.evening_end_hour <= 6):
                        raise ValidationError(
                            _(
                                "La fermeture apres minuit doit etre indiquee entre 00:30 et 06:00 "
                                "(heure du lendemain)."
                            )
                        )
                else:
                    if not (0 < record.evening_end_hour <= 24):
                        raise ValidationError(_("La fin du service soir doit etre entre 00:30 et 24:00."))
                    if record.evening_end_hour <= record.evening_start_hour:
                        raise ValidationError(_("La fin du service soir doit etre apres le debut."))

            if record.day_enabled and record.evening_enabled and not record.evening_ends_next_day:
                if record.day_end_hour > record.evening_start_hour:
                    raise ValidationError(
                        _("Les horaires jour et soir ne doivent pas se chevaucher sur le meme jour.")
                    )
                if record.day_end_hour == record.evening_start_hour:
                    pass

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._normalize_vals(vals)
        records = super().create(vals_list)
        if not self.env.context.get("refuge_skip_opening_sync"):
            records._sync_company_opening_slots()
        return records

    def write(self, vals):
        vals = dict(vals)
        self._normalize_vals(vals)
        result = super().write(vals)
        if not self.env.context.get("refuge_skip_opening_sync"):
            self._sync_company_opening_slots()
        return result

    def unlink(self):
        companies = self.mapped("company_id")
        result = super().unlink()
        companies._sync_opening_slots_from_days()
        return result

    def _sync_company_opening_slots(self):
        self.mapped("company_id")._sync_opening_slots_from_days()

    @api.model
    def _normalize_vals(self, vals):
        """Ancien format (>24 h) -> heure murale + case lendemain."""
        end = vals.get("evening_end_hour")
        if end is not None and float(end) > 24:
            vals.setdefault("evening_ends_next_day", True)
            vals["evening_end_hour"] = float(end) - 24.0
        if vals.get("evening_ends_next_day") and vals.get("evening_end_hour") is not None:
            end = float(vals["evening_end_hour"])
            if end >= 12:
                vals["evening_ends_next_day"] = False
