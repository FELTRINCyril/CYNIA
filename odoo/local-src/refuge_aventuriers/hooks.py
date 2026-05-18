from odoo import SUPERUSER_ID, api


def post_init_hook(*args):
    if len(args) == 1:
        env = args[0]
    else:
        cr, registry = args
        env = api.Environment(cr, SUPERUSER_ID, {})
    setup = env["refuge.setup.service"]
    setup.sync_opening_slot_weekdays_if_needed()
    env["res.company"].sudo()._ensure_opening_day_grid()
    setup.run_full_setup()
