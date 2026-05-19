def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    env["refuge.setup.service"].reset_refuge_clients_from_excel()
