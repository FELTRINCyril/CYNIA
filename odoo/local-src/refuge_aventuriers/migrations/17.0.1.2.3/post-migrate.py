def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    Day = env["refuge.company.opening.day"].sudo()
    for day in Day.search([]):
        vals = {}
        if day.evening_end_hour > 24:
            vals["evening_ends_next_day"] = True
            vals["evening_end_hour"] = day.evening_end_hour - 24.0
        elif day.evening_end_hour and day.evening_end_hour <= 6 and day.evening_enabled:
            vals.setdefault("evening_ends_next_day", True)
        if vals:
            day.with_context(refuge_skip_opening_sync=True).write(vals)
    env["res.company"].sudo().search([])._sync_opening_slots_from_days()
