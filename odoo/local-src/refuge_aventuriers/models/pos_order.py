from odoo import api, fields, models


class PosOrder(models.Model):
    _inherit = "pos.order"

    refuge_loyalty_reward_code = fields.Char("Code recompense fidelite")
    refuge_loyalty_points_spent = fields.Integer("Points depenses")
    refuge_loyalty_points_earned = fields.Integer("Points gagnes", readonly=True)
    refuge_loyalty_balance_after = fields.Integer("Solde fidelite apres vente", readonly=True)
    refuge_service_order_id = fields.Many2one("refuge.service.order", readonly=True)

    @api.model
    def _order_fields(self, ui_order):
        values = super()._order_fields(ui_order)
        values.update(
            {
                "refuge_loyalty_reward_code": ui_order.get("refuge_loyalty_reward_code"),
                "refuge_loyalty_points_spent": ui_order.get("refuge_loyalty_points_spent", 0),
            }
        )
        return values

    def _process_saved_order(self, draft):
        result = super()._process_saved_order(draft)
        if not draft:
            self._refuge_sync_after_payment()
        return result

    def _refuge_sync_after_payment(self):
        stock_quant = self.env["stock.quant"]
        stock_location = self.session_id.config_id.picking_type_id.default_location_src_id
        for order in self:
            if order.partner_id:
                earned_points = int(max(order.amount_total, 0))
                order.partner_id.refuge_apply_loyalty_change(
                    earned_points=earned_points,
                    spent_points=order.refuge_loyalty_points_spent,
                    amount_total=order.amount_total,
                )
                order.write(
                    {
                        "refuge_loyalty_points_earned": earned_points,
                        "refuge_loyalty_balance_after": order.partner_id.refuge_loyalty_points,
                    }
                )
            if not order.refuge_service_order_id:
                service_order = self.env["refuge.service.order"].create(
                    {
                        "source": "pos",
                        "state": "pending",
                        "partner_id": order.partner_id.id,
                        "customer_name": order.partner_id.name if order.partner_id else False,
                        "pos_order_id": order.id,
                        "order_datetime": order.date_order,
                        "line_ids": [
                            (
                                0,
                                0,
                                {
                                    "product_id": line.product_id.id,
                                    "qty": line.qty,
                                    "price_unit": line.price_unit,
                                },
                            )
                            for line in order.lines
                            if line.price_subtotal >= 0
                        ],
                    }
                )
                order.refuge_service_order_id = service_order.id
            for line in order.lines.filtered(lambda l: l.product_id.type == "product" and l.price_subtotal >= 0):
                bom = self.env["mrp.bom"]._bom_find(line.product_id, bom_type="phantom")[line.product_id]
                if not bom:
                    continue
                _boms, components = bom.explode(line.product_id, line.qty)
                for component_line, data in components:
                    stock_quant._update_available_quantity(
                        component_line.product_id,
                        stock_location,
                        quantity=-data["qty"],
                    )
