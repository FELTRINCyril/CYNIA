def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    setup = env["refuge.setup.service"]
    config = env["pos.config"].sudo().search([("name", "=", "Refuge des Aventuriers")], limit=1)
    if not config:
        config = env["pos.config"].sudo().search([("module_pos_restaurant", "=", True)], limit=1)
    if not config:
        return
    setup._ensure_pos_payment_methods(config)
    setup._ensure_pos_restaurant_tables(config)
