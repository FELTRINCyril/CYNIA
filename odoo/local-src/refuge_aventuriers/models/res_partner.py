import json

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

REFUGE_LOYALTY_DISCOUNT_REWARDS = (
    ("discount_5", 50, "Remise 5 %"),
    ("discount_10", 100, "Remise 10 %"),
)
REFUGE_FREE_DRINK_CODE = "free_drink"
REFUGE_FREE_DRINK_POINTS = 200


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
            points = partner.refuge_get_loyalty_points()
            if points >= REFUGE_FREE_DRINK_POINTS:
                partner.refuge_loyalty_status = "Palier boisson offerte"
            elif points >= 100:
                partner.refuge_loyalty_status = "Palier 10 %"
            elif points >= 50:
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
                card = partner._refuge_get_loyalty_card()
                if card:
                    card.sudo().write({"points": 0})

    def _refuge_product_is_free_drink_eligible(self, product):
        max_price = self.env.company.refuge_loyalty_free_drink_max_price or 8.0
        return (
            product
            and product.sale_ok
            and product.available_in_pos
            and product.default_code != "REFUGE_LOYALTY_REWARD"
            and product.list_price > 0
            and product.list_price <= max_price
        )

    def refuge_loyalty_cart_eligible_drinks(self, line_specs):
        """Boissons du panier eligibles a l'offre (prix <= plafond)."""
        self.ensure_one()
        eligible = []
        Product = self.env["product.product"].sudo()
        for spec in line_specs or []:
            product = Product.browse(spec.get("product_id")).exists()
            qty = int(spec.get("qty") or 0)
            if qty <= 0 or not self._refuge_product_is_free_drink_eligible(product):
                continue
            eligible.append(
                {
                    "id": product.id,
                    "name": product.name,
                    "price": product.list_price,
                    "qty": qty,
                    "max_free_units": qty,
                }
            )
        return eligible

    def refuge_loyalty_get_options_payload(self, line_specs):
        """Catalogue fidelite pour l'UI (cumul possible selon les points)."""
        self.ensure_one()
        self.refuge_expire_points_if_needed()
        points = self.refuge_get_loyalty_points()
        base_total = self._refuge_loyalty_base_total(line_specs)
        max_price = self.env.company.refuge_loyalty_free_drink_max_price or 8.0
        cart_drinks = self.refuge_loyalty_cart_eligible_drinks(line_specs)
        max_free_drinks = points // REFUGE_FREE_DRINK_POINTS if points >= REFUGE_FREE_DRINK_POINTS else 0

        discount_options = []
        for code, cost, label in REFUGE_LOYALTY_DISCOUNT_REWARDS:
            discount_options.append(
                {
                    "code": code,
                    "points": cost,
                    "label": label,
                    "reward_type": "discount",
                }
            )

        return {
            "points": points,
            "max_free_drink_price": max_price,
            "cart_eligible_drinks": cart_drinks,
            "max_free_drinks": max_free_drinks,
            "has_eligible_in_cart": bool(cart_drinks),
            "discount_options": discount_options,
            "free_drink_points": REFUGE_FREE_DRINK_POINTS,
            "base_total": base_total,
        }

    @api.model
    def _refuge_loyalty_base_total(self, line_specs):
        total = 0.0
        for spec in line_specs or []:
            product = self.env["product.product"].sudo().browse(spec.get("product_id")).exists()
            if not product or product.default_code == "REFUGE_LOYALTY_REWARD":
                continue
            qty = float(spec.get("qty") or 0)
            if qty <= 0:
                continue
            total += product.list_price * qty
        return total

    def refuge_loyalty_compute_selection_cost(self, discount_code, free_units_count):
        cost = 0
        if discount_code == "discount_5":
            cost += 50
        elif discount_code == "discount_10":
            cost += 100
        cost += int(free_units_count) * REFUGE_FREE_DRINK_POINTS
        return cost

    def refuge_loyalty_resolve_selections(self, selections, line_specs):
        """
        Valide un cumul de recompenses.
        selections: {discount_code: str|False, free_units: [{product_id, units}, ...]}
        """
        self.ensure_one()
        self.refuge_expire_points_if_needed()
        points = self.refuge_get_loyalty_points()
        base_total = self._refuge_loyalty_base_total(line_specs)
        if base_total <= 0 and (selections.get("discount_code") or selections.get("free_units")):
            raise UserError(_("Ajoutez au moins un article avant d'utiliser vos points."))

        discount_code = selections.get("discount_code") or False
        free_units = selections.get("free_units") or []
        if discount_code and discount_code not in {c for c, _, _ in REFUGE_LOYALTY_DISCOUNT_REWARDS}:
            raise UserError(_("Remise de fidelite inconnue."))

        total_free_units = sum(int(item.get("units") or 0) for item in free_units)
        points_cost = self.refuge_loyalty_compute_selection_cost(discount_code, total_free_units)
        if points_cost > points:
            raise UserError(
                _("Points insuffisants (%(need)s pts requis, %(have)s disponibles).")
                % {"need": points_cost, "have": points}
            )

        rewards = []
        amount_after_free = base_total
        free_product_applications = []

        cart_qty = {}
        for spec in line_specs or []:
            pid = spec.get("product_id")
            cart_qty[pid] = cart_qty.get(pid, 0) + int(spec.get("qty") or 0)

        for item in free_units:
            product_id = item.get("product_id")
            units = int(item.get("units") or 0)
            if units <= 0:
                continue
            product = self.env["product.product"].sudo().browse(product_id).exists()
            if not product:
                raise UserError(_("Produit introuvable."))
            if not self._refuge_product_is_free_drink_eligible(product):
                max_price = self.env.company.refuge_loyalty_free_drink_max_price or 8.0
                raise UserError(
                    _("%(name)s n'est pas eligible (ajoutez une boisson a %(max).2f EUR max.).")
                    % {"name": product.display_name, "max": max_price}
                )
            if units > cart_qty.get(product_id, 0):
                raise UserError(
                    _("Impossible d'offrir %(units)s unite(s) de %(name)s : quantite insuffisante dans le panier.")
                    % {"units": units, "name": product.display_name}
                )
            line_free_amount = product.list_price * units
            amount_after_free -= line_free_amount
            free_product_applications.append(
                {
                    "product_id": product.id,
                    "units": units,
                    "amount": line_free_amount,
                    "label": _("Boisson offerte : %s", product.display_name),
                }
            )
            rewards.append(
                {
                    "code": REFUGE_FREE_DRINK_CODE,
                    "points": REFUGE_FREE_DRINK_POINTS * units,
                    "reward_type": "product",
                    "product_id": product.id,
                    "units": units,
                    "amount": line_free_amount,
                }
            )

        discount_amount = 0.0
        if discount_code:
            discount_map = {"discount_5": 0.05, "discount_10": 0.10}
            rate = discount_map.get(discount_code)
            if not rate:
                raise UserError(_("Remise de fidelite inconnue."))
            discount_base = max(amount_after_free, 0.0)
            discount_amount = round(discount_base * rate, 2)
            if discount_amount <= 0:
                raise UserError(_("Montant de remise invalide pour ce panier."))
            label = next(l for c, _, l in REFUGE_LOYALTY_DISCOUNT_REWARDS if c == discount_code)
            cost_pts = 50 if discount_code == "discount_5" else 100
            rewards.append(
                {
                    "code": discount_code,
                    "points": cost_pts,
                    "reward_type": "discount",
                    "amount": discount_amount,
                    "label": label,
                }
            )

        return {
            "rewards": rewards,
            "points_spent": points_cost,
            "discount_code": discount_code,
            "discount_amount": discount_amount,
            "free_product_applications": free_product_applications,
            "reward_codes_json": json.dumps(
                {
                    "discount": discount_code,
                    "free_units": free_units,
                }
            ),
        }

    def refuge_deduct_loyalty_points(self, spent_points):
        """Decompte immediat (commande table / reservation de points)."""
        self.ensure_one()
        spent_points = int(spent_points or 0)
        if spent_points <= 0:
            return
        self.refuge_apply_loyalty_change(earned_points=0, spent_points=spent_points, amount_total=0.0)

    def refuge_refund_loyalty_points(self, spent_points):
        """Rembourse les points si une commande brouillon est annulee."""
        self.ensure_one()
        spent_points = int(spent_points or 0)
        if spent_points <= 0:
            return
        self.refuge_apply_loyalty_change(earned_points=spent_points, spent_points=0, amount_total=0.0)

    def refuge_apply_loyalty_change(self, earned_points=0, spent_points=0, amount_total=0.0):
        self.ensure_one()
        self.refuge_expire_points_if_needed()
        new_points = max(self.refuge_loyalty_points - spent_points, 0) + earned_points
        self.write(
            {
                "refuge_loyalty_points": new_points,
                "refuge_loyalty_last_activity": fields.Date.today(),
                "refuge_total_spent": self.refuge_total_spent + amount_total,
            }
        )
        self._refuge_ensure_loyalty_card(points=new_points)

    @api.model
    def cron_expire_refuge_points(self):
        stale_partners = self.search(
            [
                ("refuge_loyalty_points", ">", 0),
                ("refuge_loyalty_last_activity", "<=", fields.Date.today() - relativedelta(months=6)),
            ]
        )
        stale_partners.refuge_expire_points_if_needed()
