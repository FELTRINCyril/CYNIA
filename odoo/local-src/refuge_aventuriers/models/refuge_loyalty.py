# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import UserError

REFUGE_LOYALTY_PROGRAM_XMLID = "refuge_aventuriers.refuge_loyalty_program"


class ResCompany(models.Model):
    _inherit = "res.company"

    refuge_loyalty_free_drink_max_price = fields.Float(
        string="Plafond boisson offerte (EUR)",
        default=8.0,
        help="Prix TTC maximum des produits eligibles a la recompense « boisson offerte » (200 pts).",
    )

    def _get_refuge_loyalty_program(self):
        return self.env.ref(REFUGE_LOYALTY_PROGRAM_XMLID, raise_if_not_found=False)

    def _refuge_free_drink_product_domain(self):
        self.ensure_one()
        max_price = self.refuge_loyalty_free_drink_max_price or 8.0
        return [
            ("sale_ok", "=", True),
            ("available_in_pos", "=", True),
            ("default_code", "!=", "REFUGE_LOYALTY_REWARD"),
            ("list_price", ">", 0),
            ("list_price", "<=", max_price),
        ]

    def refuge_get_free_drink_products(self):
        self.ensure_one()
        Product = self.env["product.product"].sudo()
        products = Product.search(
            self._refuge_free_drink_product_domain(),
            order="list_price, name",
        )
        return products

    def _sync_refuge_loyalty_free_drink_reward(self):
        """Met a jour la recompense produit Odoo avec les boissons eligibles."""
        program = self._get_refuge_loyalty_program()
        if not program:
            return
        reward = program.reward_ids.filtered(
            lambda r: r.reward_type == "product" and r.required_points >= 200
        )[:1]
        if not reward:
            return
        products = self.refuge_get_free_drink_products()
        reward.sudo().write({"reward_product_ids": [(6, 0, products.ids)]})

    def _ensure_refuge_loyalty_program(self):
        """Programme de fidelite Odoo (Coupons & Fidelite) — regles SAE6."""
        Program = self.env["loyalty.program"].sudo()
        Rule = self.env["loyalty.rule"].sudo()
        Reward = self.env["loyalty.reward"].sudo()
        program = self.env.ref(REFUGE_LOYALTY_PROGRAM_XMLID, raise_if_not_found=False)
        company = self.env.company
        program_values = {
            "name": "Fidelite — Refuge des Aventuriers",
            "program_type": "loyalty",
            "applies_on": "both",
            "trigger": "auto",
            "portal_visible": True,
            "portal_point_name": "Points",
            "company_id": company.id,
            "currency_id": company.currency_id.id,
        }
        if program:
            program.write(program_values)
        else:
            program = Program.create(program_values)
            self.env["ir.model.data"].sudo().create(
                {
                    "name": "refuge_loyalty_program",
                    "module": "refuge_aventuriers",
                    "model": "loyalty.program",
                    "res_id": program.id,
                    "noupdate": True,
                }
            )

        rule = program.rule_ids[:1]
        rule_values = {
            "program_id": program.id,
            "reward_point_mode": "money",
            "reward_point_amount": 1.0,
            "minimum_amount": 0.0,
        }
        if rule:
            rule.write(rule_values)
        else:
            Rule.create(rule_values)

        discount_rewards = {
            50: (_("Remise 5 %"), 5.0),
            100: (_("Remise 10 %"), 10.0),
        }
        for points, (label, percent) in discount_rewards.items():
            reward = program.reward_ids.filtered(
                lambda r: r.reward_type == "discount" and int(r.required_points) == points
            )[:1]
            vals = {
                "program_id": program.id,
                "reward_type": "discount",
                "required_points": points,
                "discount": percent,
                "discount_mode": "percent",
                "discount_applicability": "order",
                "description": label,
            }
            if reward:
                reward.write(vals)
            else:
                Reward.create(vals)

        free_reward = program.reward_ids.filtered(
            lambda r: r.reward_type == "product" and int(r.required_points) >= 200
        )[:1]
        free_vals = {
            "program_id": program.id,
            "reward_type": "product",
            "required_points": 200,
            "reward_product_qty": 1,
            "description": _("Boisson offerte (max %(price).2f EUR)", price=company.refuge_loyalty_free_drink_max_price),
        }
        if free_reward:
            free_reward.write(free_vals)
        else:
            Reward.create(free_vals)

        company._sync_refuge_loyalty_free_drink_reward()
        return program

    def write(self, vals):
        res = super().write(vals)
        if "refuge_loyalty_free_drink_max_price" in vals:
            for company in self:
                company._sync_refuge_loyalty_free_drink_reward()
                free_reward = company._get_refuge_loyalty_program().reward_ids.filtered(
                    lambda r: r.reward_type == "product" and r.required_points >= 200
                )[:1]
                if free_reward:
                    free_reward.description = _(
                        "Boisson offerte (max %(price).2f EUR)",
                        price=company.refuge_loyalty_free_drink_max_price,
                    )
        return res


class ResPartnerRefugeLoyalty(models.Model):
    _inherit = "res.partner"

    def _refuge_loyalty_program(self):
        return self.env.company._get_refuge_loyalty_program()

    def _refuge_get_loyalty_card(self):
        self.ensure_one()
        program = self._refuge_loyalty_program()
        if not program:
            return self.env["loyalty.card"]
        return (
            self.env["loyalty.card"]
            .sudo()
            .search([("partner_id", "=", self.id), ("program_id", "=", program.id)], limit=1)
        )

    def _refuge_ensure_loyalty_card(self, points=False):
        self.ensure_one()
        program = self._refuge_loyalty_program()
        if not program:
            return self.env["loyalty.card"]
        card = self._refuge_get_loyalty_card()
        card_points = points if points is not False else self.refuge_loyalty_points
        if card:
            if points is not False:
                card.sudo().write({"points": card_points})
        else:
            card = self.env["loyalty.card"].sudo().create(
                {
                    "program_id": program.id,
                    "partner_id": self.id,
                    "points": card_points,
                }
            )
        return card

    def refuge_get_loyalty_points(self):
        """Solde affiché : champ métier refuge_loyalty_points (carte Odoo synchronisée)."""
        self.ensure_one()
        self.refuge_expire_points_if_needed()
        points = int(self.refuge_loyalty_points or 0)
        card = self._refuge_get_loyalty_card()
        if card and int(card.points) != points:
            card.sudo().write({"points": points})
        return points

    def refuge_get_free_drink_products_data(self):
        products = self.env.company.refuge_get_free_drink_products()
        return [
            {
                "id": product.id,
                "name": product.name,
                "price": product.list_price,
                "category": product.pos_categ_ids[:1].name if product.pos_categ_ids else "",
            }
            for product in products
        ]
