def migrate(cr, version):
    """Repare les commandes POS sans pos_reference (erreur Continuer la vente)."""
    cr.execute(
        """
        SELECT id FROM pos_order
        WHERE pos_reference IS NULL
           OR pos_reference = ''
           OR pos_reference IN ('false', 'False', '0')
        """
    )
    order_ids = [row[0] for row in cr.fetchall()]
    if not order_ids:
        return
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    env["pos.order"].browse(order_ids)._refuge_ensure_pos_reference()
