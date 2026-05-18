def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    Day = env["refuge.company.opening.day"].sudo()
    for company in env["res.company"].sudo().search([]):
        monday = Day.search([("company_id", "=", company.id), ("weekday", "=", "0")], limit=1)
        sunday = Day.search([("company_id", "=", company.id), ("weekday", "=", "6")], limit=1)
        if monday:
            monday.with_context(refuge_skip_opening_sync=True).write(
                {
                    "is_closed": True,
                    "day_enabled": False,
                    "evening_enabled": False,
                }
            )
        if sunday:
            sunday.with_context(refuge_skip_opening_sync=True).write(
                {
                    "is_closed": False,
                    "day_enabled": True,
                    "evening_enabled": True,
                    "evening_start_hour": 17.5,
                    "evening_end_hour": 1.0,
                    "evening_ends_next_day": True,
                }
            )
        company._sync_opening_slots_from_days()
        if env["hr.employee"].sudo().search_count([]):
            company.generate_schedule_template_from_preferences()
