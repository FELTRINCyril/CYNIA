def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env["res.company"].sudo().search([]):
        if env["hr.employee"].sudo().search_count([]):
            company.generate_schedule_template_from_preferences()
