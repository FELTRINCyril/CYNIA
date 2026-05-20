# -*- coding: utf-8 -*-
"""Synchronise dispos + modele type + regenere les semaines brouillon."""


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    from odoo.addons.refuge_aventuriers.models.refuge_reference_data import (
        AVAILABILITY_SYMBOL_MAP,
        REFUGE_REFERENCE_AVAILABILITY_ROWS,
        REFUGE_REFERENCE_EMPLOYEES,
    )

    env = api.Environment(cr, SUPERUSER_ID, {})
    Availability = env["refuge.employee.availability"].sudo()
    for row in REFUGE_REFERENCE_AVAILABILITY_ROWS:
        employee = env["hr.employee"].sudo().search([("name", "=", row["name"])], limit=1)
        if not employee:
            continue
        spec = next(
            (item for item in REFUGE_REFERENCE_EMPLOYEES if f"{item['first_name']} {item['last_name']}" == row["name"]),
            None,
        )
        for weekday, symbol in row["days"].items():
            record = Availability.search(
                [("employee_id", "=", employee.id), ("weekday", "=", weekday)],
                limit=1,
            )
            vals = {"availability": AVAILABILITY_SYMBOL_MAP.get(symbol, "unavailable")}
            if record:
                record.write(vals)
            else:
                Availability.create(
                    {
                        "employee_id": employee.id,
                        "weekday": weekday,
                        **vals,
                    }
                )

    env["res.company"].sudo().search([]).generate_schedule_template_from_preferences()
