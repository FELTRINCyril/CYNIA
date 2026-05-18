def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    Week = env["refuge.schedule.week"].sudo()
    for week in Week.search([("shift_ids", "!=", False)]):
        week.customized = True
    env["res.company"].sudo().search([])._apply_template_to_open_weeks()
