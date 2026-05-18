def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    env["refuge.setup.service"].sync_reference_team_data()
    for company in env["res.company"].sudo().search([]):
        company.generate_schedule_template_from_preferences()
