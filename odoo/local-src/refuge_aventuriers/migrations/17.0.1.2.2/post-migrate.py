from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Company = env["res.company"].sudo()
    Day = env["refuge.company.opening.day"].sudo()
    for company in Company.search([]):
        if Day.search([("company_id", "=", company.id)], limit=1):
            continue
        Day = Day.with_context(refuge_skip_opening_sync=True)
        for weekday in [str(value) for value in range(7)]:
            slots = company.refuge_opening_slot_ids.filtered(lambda slot, wd=weekday: slot.weekday == wd)
            jour = slots.filtered(lambda slot: slot.label == "Jour")[:1]
            soir = slots.filtered(lambda slot: slot.label == "Soir")[:1]
            Day.create(
                {
                    "company_id": company.id,
                    "weekday": weekday,
                    "is_closed": not slots,
                    "day_enabled": bool(jour),
                    "day_start_hour": jour.start_hour if jour else 10.0,
                    "day_end_hour": jour.end_hour if jour else 17.5,
                    "evening_enabled": bool(soir),
                    "evening_start_hour": soir.start_hour if soir else 17.5,
                    "evening_end_hour": soir.end_hour if soir else 25.0,
                }
            )
        company._sync_opening_slots_from_days()

    env["refuge.setup.service"].sync_opening_slot_weekdays_if_needed()
