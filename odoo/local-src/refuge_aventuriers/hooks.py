from odoo import SUPERUSER_ID, api


def post_init_hook(*args):
    if len(args) == 1:
        env = args[0]
    else:
        cr, registry = args
        env = api.Environment(cr, SUPERUSER_ID, {})
    env["refuge.setup.service"].run_full_setup()
