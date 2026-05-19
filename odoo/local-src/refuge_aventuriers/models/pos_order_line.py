# -*- coding: utf-8 -*-

from odoo import models


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    def _export_for_ui(self, orderline):
        result = super()._export_for_ui(orderline)
        if (
            orderline.is_reward_line
            and orderline.reward_id
            and orderline.reward_id.reward_type == "product"
            and orderline.product_id
        ):
            result["reward_product_id"] = orderline.product_id.id
        return result
