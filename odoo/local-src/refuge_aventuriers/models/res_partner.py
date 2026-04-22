from dateutil.relativedelta import relativedelta

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    refuge_partner_type = fields.Selection(
        [
            ("client", "Client"),
            ("supplier", "Fournisseur"),
            ("other", "Autre"),
        ],
        default="other",
        string="Type Refuge",
    )
    refuge_first_visit_date = fields.Date("Premiere visite")
    refuge_birthdate = fields.Date("Date de naissance")
    refuge_loyalty_points = fields.Integer("Points fidelite", default=0)
    refuge_loyalty_last_activity = fields.Date("Derniere activite fidelite")
    refuge_total_spent = fields.Float("Montant total depense", digits="Product Price", default=0.0)
    # Alias technique pour compatibilite avec les metadonnees existantes.
    refuge_notes = fields.Html(related="comment", store=True, readonly=False)
    refuge_loyalty_status = fields.Char(
        "Statut fidelite",
        compute="_compute_refuge_loyalty_status",
    )
    refuge_supplierinfo_ids = fields.One2many(
        "product.supplierinfo",
        "partner_id",
        string="Produits fournis",
    )

    @api.depends("refuge_loyalty_points")
    def _compute_refuge_loyalty_status(self):
        for partner in self:
            if partner.refuge_loyalty_points >= 200:
                partner.refuge_loyalty_status = "Palier boisson offerte"
            elif partner.refuge_loyalty_points >= 100:
                partner.refuge_loyalty_status = "Palier 10 %"
            elif partner.refuge_loyalty_points >= 50:
                partner.refuge_loyalty_status = "Palier 5 %"
            else:
                partner.refuge_loyalty_status = "Aucun palier"

    def refuge_expire_points_if_needed(self):
        today = fields.Date.today()
        for partner in self:
            if (
                partner.refuge_loyalty_points
                and partner.refuge_loyalty_last_activity
                and partner.refuge_loyalty_last_activity <= today - relativedelta(months=6)
            ):
                partner.refuge_loyalty_points = 0

    def refuge_apply_loyalty_change(self, earned_points=0, spent_points=0, amount_total=0.0):
        self.ensure_one()
        self.refuge_expire_points_if_needed()
        self.write(
            {
                "refuge_loyalty_points": max(self.refuge_loyalty_points - spent_points, 0) + earned_points,
                "refuge_loyalty_last_activity": fields.Date.today(),
                "refuge_total_spent": self.refuge_total_spent + amount_total,
            }
        )

    @api.model
    def cron_expire_refuge_points(self):
        stale_partners = self.search(
            [
                ("refuge_loyalty_points", ">", 0),
                ("refuge_loyalty_last_activity", "<=", fields.Date.today() - relativedelta(months=6)),
            ]
        )
        stale_partners.refuge_expire_points_if_needed()
