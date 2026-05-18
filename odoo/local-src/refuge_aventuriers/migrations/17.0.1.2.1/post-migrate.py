from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["refuge.setup.service"].sync_opening_slot_weekdays_if_needed()
