# -*- coding: utf-8 -*-
"""Contrat 24 h/semaine + regeneration du modele type planning."""


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    employees = env["hr.employee"].sudo().search([])
    for employee in employees:
        hours = employee.refuge_weekly_hours
        if not hours or abs(hours - 20.0) < 0.01:
            employee.refuge_weekly_hours = 24.0

    companies = env["res.company"].sudo().search([])
    if companies:
        companies.generate_schedule_template_from_preferences()
