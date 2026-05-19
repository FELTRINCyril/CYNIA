# -*- coding: utf-8 -*-

def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    company = env.company
    company._ensure_refuge_loyalty_program()

    Order = env["pos.order"].sudo()
    draft_with_loyalty = Order.search(
        [
            ("state", "=", "draft"),
            ("refuge_loyalty_points_spent", ">", 0),
            ("refuge_loyalty_points_deducted", "=", False),
            ("partner_id", "!=", False),
        ]
    )
    for order in draft_with_loyalty:
        order.partner_id.refuge_deduct_loyalty_points(order.refuge_loyalty_points_spent)
        order.refuge_loyalty_points_deducted = True
