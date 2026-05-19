import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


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

    @api.model
    def _refuge_build_pos_reference(self, session, sequence_number, login_number=None):
        login_number = login_number if login_number is not None else session.login_number
        uid = f"{session.id:05d}-{login_number:03d}-{sequence_number:04d}"
        return f"Order {uid}", uid

    def _refuge_ensure_pos_reference(self):
        for order in self:
            reference = order.pos_reference
            if reference and isinstance(reference, str):
                continue
            session = order.session_id
            if not session:
                continue
            sequence_number = order.sequence_number or session.sequence_number
            pos_reference, _uid = self._refuge_build_pos_reference(session, sequence_number)
            order.write(
                {
                    "pos_reference": pos_reference,
                    "sequence_number": sequence_number,
                }
            )
            if session.sequence_number <= sequence_number:
                session.sudo().write({"sequence_number": sequence_number + 1})

    @api.model
    def _export_for_ui(self, order):
        order._refuge_ensure_pos_reference()
        data = super()._export_for_ui(order)
        data.update(
            {
                "refuge_loyalty_reward_code": order.refuge_loyalty_reward_code,
                "refuge_loyalty_points_spent": order.refuge_loyalty_points_spent or 0,
                "refuge_loyalty_reward_amount": 0,
            }
        )
        return data

    def _generate_pos_order_invoice(self):
        """Facture sans PDF : wkhtmltopdf est souvent indisponible en dev Docker."""
        try:
            return super(PosOrder, self.with_context(generate_pdf=False))._generate_pos_order_invoice()
        except Exception as error:
            _logger.warning(
                "Refuge POS : facture creee sans document PDF (%s: %s)",
                type(error).__name__,
                error,
            )
            orders_with_move = self.filtered("account_move")
            if orders_with_move:
                return {
                    "name": "Customer Invoice",
                    "view_mode": "form",
                    "view_id": self.env.ref("account.view_move_form").id,
                    "res_model": "account.move",
                    "type": "ir.actions.act_window",
                    "target": "current",
                    "res_id": orders_with_move.account_move[:1].id,
                }
            raise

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
