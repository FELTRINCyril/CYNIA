# Recalcule les nomenclatures cocktails (conversion cl -> fraction de citron vert).

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    setup = env["refuge.setup.service"].sudo()
    try:
        workbook = setup._load_workbook_data()
        products_rows = workbook.get("Produits")
        if not products_rows or len(products_rows) <= 1:
            return
        refs = setup._ensure_reference_data()
        suppliers = setup._ensure_suppliers(workbook["Fournisseurs"])
        products = setup._ensure_products(products_rows, refs, suppliers)
        setup._ensure_boms(products_rows, products)
    except Exception:
        pass
