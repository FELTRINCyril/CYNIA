# Reimport clients depuis l'Excel : points fidélité + date derniere activité (correctif expiration).

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    setup = env["refuge.setup.service"].sudo()
    try:
        workbook = setup._load_workbook_data()
        rows = workbook.get("Clients")
        if rows and len(rows) > 1:
            setup._ensure_clients(rows)
    except Exception:
        # Fichier Excel absent ou base sans workbook : ignorer
        pass
