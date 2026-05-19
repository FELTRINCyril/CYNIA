# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestRefugeLoyalty(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company._ensure_refuge_loyalty_program()
        cls.Partner = cls.env["res.partner"].sudo()
        cls.PosOrder = cls.env["pos.order"].sudo()
        cls.Product = cls.env["product.product"].sudo()
        cls.Table = cls.env["refuge.table"].sudo()

        cls.partner = cls.Partner.create(
            {
                "name": "Test Fidelite",
                "email": "test.fidelite@refuge.test",
                "refuge_partner_type": "client",
                "refuge_loyalty_points": 300,
                "refuge_loyalty_last_activity": "2026-01-01",
            }
        )
        cls.partner._refuge_ensure_loyalty_card(points=300)

        cls.table = cls.Table.search([("active", "=", True)], limit=1)
        if not cls.table:
            cls.table = cls.Table.create({"name": "Test T1", "token": "test-loyalty-token"})

        cls.drink = cls.Product.search(
            cls.company._refuge_free_drink_product_domain(),
            limit=1,
        )
        cls.food = cls.Product.search(
            [
                ("sale_ok", "=", True),
                ("available_in_pos", "=", True),
                ("list_price", ">", 8),
                ("default_code", "!=", "REFUGE_LOYALTY_REWARD"),
            ],
            limit=1,
        )
        if not cls.drink or not cls.food:
            raise AssertionError("Produits de test introuvables (boisson <=8€ et plat)")

    def _line_specs(self, drink_qty=1, food_qty=1):
        return [
            {"product_id": self.drink.id, "qty": drink_qty},
            {"product_id": self.food.id, "qty": food_qty},
        ]

    def test_resolve_cumulative_300pts(self):
        """300 pts = boisson (200) + 10% (100)."""
        resolved = self.partner.refuge_loyalty_resolve_selections(
            {
                "discount_code": "discount_10",
                "free_units": [{"product_id": self.drink.id, "units": 1}],
            },
            self._line_specs(),
        )
        self.assertEqual(resolved["points_spent"], 300)
        self.assertAlmostEqual(resolved["discount_amount"], 0.1 * (self.food.list_price), places=2)

    def test_resolve_260pts_rejects_10pct(self):
        """260 pts = boisson + 5% OK, pas 10%."""
        self.partner.write({"refuge_loyalty_points": 260})
        self.partner._refuge_ensure_loyalty_card(points=260)
        resolved = self.partner.refuge_loyalty_resolve_selections(
            {
                "discount_code": "discount_5",
                "free_units": [{"product_id": self.drink.id, "units": 1}],
            },
            self._line_specs(),
        )
        self.assertEqual(resolved["points_spent"], 250)
        with self.assertRaises(UserError):
            self.partner.refuge_loyalty_resolve_selections(
                {
                    "discount_code": "discount_10",
                    "free_units": [{"product_id": self.drink.id, "units": 1}],
                },
                self._line_specs(),
            )

    def test_table_order_deduct_and_cancel_refund(self):
        """Points debites a la creation, rembourses a l'annulation."""
        self.partner.write({"refuge_loyalty_points": 300})
        self.partner._refuge_ensure_loyalty_card(points=300)
        selections = {
            "discount_code": "discount_5",
            "free_units": [{"product_id": self.drink.id, "units": 1}],
        }
        order = self.PosOrder.refuge_create_table_order(
            self.table,
            self._line_specs(),
            partner=self.partner,
            loyalty_selections=selections,
        )
        self.assertTrue(order.refuge_loyalty_points_deducted)
        self.assertEqual(order.refuge_loyalty_points_spent, 250)
        self.assertEqual(self.partner.refuge_get_loyalty_points(), 50)

        order.action_pos_order_cancel()
        self.assertEqual(self.partner.refuge_get_loyalty_points(), 300)
        self.assertFalse(order.refuge_loyalty_points_deducted)

    def test_table_order_has_discount_line(self):
        """La remise % doit apparaitre sur la commande POS."""
        self.partner.write({"refuge_loyalty_points": 100})
        self.partner._refuge_ensure_loyalty_card(points=100)
        order = self.PosOrder.refuge_create_table_order(
            self.table,
            [{"product_id": self.food.id, "qty": 1}],
            partner=self.partner,
            loyalty_selections={"discount_code": "discount_10", "free_units": []},
        )
        discount_lines = order.lines.filtered(lambda l: l.price_unit < 0)
        self.assertTrue(discount_lines, "Ligne de remise absente")
        self.assertTrue(discount_lines.filtered("is_reward_line"))

    def test_double_draft_blocks_insufficient_points(self):
        """Deux commandes brouillon ne peuvent pas depenser plus que le solde."""
        self.partner.write({"refuge_loyalty_points": 250})
        self.partner._refuge_ensure_loyalty_card(points=250)
        selections = {
            "discount_code": False,
            "free_units": [{"product_id": self.drink.id, "units": 1}],
        }
        self.PosOrder.refuge_create_table_order(
            self.table,
            self._line_specs(),
            partner=self.partner,
            loyalty_selections=selections,
        )
        self.assertEqual(self.partner.refuge_get_loyalty_points(), 50)
        with self.assertRaises(UserError):
            self.PosOrder.refuge_create_table_order(
                self.table,
                self._line_specs(),
                partner=self.partner,
                loyalty_selections=selections,
            )

    def test_validate_coupon_allows_pre_deducted_table_order(self):
        """Le POS doit pouvoir valider une commande table dont les points sont deja debites."""
        self.partner.write({"refuge_loyalty_points": 200})
        self.partner._refuge_ensure_loyalty_card(points=200)
        order = self.PosOrder.refuge_create_table_order(
            self.table,
            [{"product_id": self.drink.id, "qty": 1}],
            partner=self.partner,
            loyalty_selections={
                "discount_code": False,
                "free_units": [{"product_id": self.drink.id, "units": 1}],
            },
        )
        card = self.partner._refuge_get_loyalty_card()
        point_changes = {card.id: -order.refuge_loyalty_points_spent}
        result = order.validate_coupon_programs(point_changes, [])
        self.assertTrue(result.get("successful"), result.get("payload"))

    def test_validate_coupon_empty_recordset_like_pos(self):
        """Comme le POS : validate_coupon_programs([]) doit compenser les brouillons table."""
        self.partner.write({"refuge_loyalty_points": 114})
        self.partner._refuge_ensure_loyalty_card(points=114)
        order = self.PosOrder.refuge_create_table_order(
            self.table,
            [{"product_id": self.food.id, "qty": 1}],
            partner=self.partner,
            loyalty_selections={"discount_code": "discount_10", "free_units": []},
        )
        self.assertEqual(self.partner.refuge_get_loyalty_points(), 14)
        card = self.partner._refuge_get_loyalty_card()
        result = self.PosOrder.validate_coupon_programs({card.id: -100}, [])
        self.assertTrue(result.get("successful"), result.get("payload"))
        self.assertEqual(order.refuge_loyalty_points_spent, 100)

    def test_confirm_coupon_no_double_deduct(self):
        """confirm_coupon_programs ne doit pas re-debiter une commande table."""
        self.partner.write({"refuge_loyalty_points": 300})
        self.partner._refuge_ensure_loyalty_card(points=300)
        order = self.PosOrder.refuge_create_table_order(
            self.table,
            self._line_specs(),
            partner=self.partner,
            loyalty_selections={
                "discount_code": "discount_10",
                "free_units": [{"product_id": self.drink.id, "units": 1}],
            },
        )
        balance_after_create = self.partner.refuge_get_loyalty_points()
        self.assertEqual(balance_after_create, 0)
        coupon_data = {}
        for line in order.lines.filtered("is_reward_line"):
            if not line.coupon_id:
                continue
            cid = line.coupon_id.id
            coupon_data.setdefault(
                cid,
                {"points": 0, "program_id": line.reward_id.program_id.id, "line_codes": []},
            )
            coupon_data[cid]["points"] -= int(line.points_cost or 0)
            if line.reward_identifier_code:
                coupon_data[cid]["line_codes"].append(line.reward_identifier_code)
        order.confirm_coupon_programs(coupon_data)
        self.assertEqual(self.partner.refuge_get_loyalty_points(), balance_after_create)

    def test_get_loyalty_points_syncs_card(self):
        """Le solde affiché resynchronise la carte Odoo si elle diverge."""
        self.partner.write({"refuge_loyalty_points": 120})
        card = self.partner._refuge_ensure_loyalty_card(points=999)
        self.assertEqual(self.partner.refuge_get_loyalty_points(), 120)
        self.assertEqual(int(card.points), 120)

    def test_payment_earn_only_after_deduct(self):
        """Apres paiement : pas de double debit, points gagnes sur total."""
        self.partner.write({"refuge_loyalty_points": 200})
        self.partner._refuge_ensure_loyalty_card(points=200)
        order = self.PosOrder.refuge_create_table_order(
            self.table,
            [{"product_id": self.drink.id, "qty": 1}],
            partner=self.partner,
            loyalty_selections={
                "discount_code": False,
                "free_units": [{"product_id": self.drink.id, "units": 1}],
            },
        )
        self.assertEqual(self.partner.refuge_get_loyalty_points(), 0)
        paid_total = order.amount_total
        order._refuge_sync_after_payment()
        expected = 0 + int(max(paid_total, 0))
        self.assertEqual(self.partner.refuge_get_loyalty_points(), expected)
