# pylint: disable=invalid-name
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    company = env.company
    company._ensure_refuge_loyalty_program()
    clients = env["res.partner"].sudo().search([("refuge_partner_type", "=", "client")])
    for partner in clients:
        partner._refuge_ensure_loyalty_card(points=partner.refuge_loyalty_points)
    _logger.info(
        "Refuge fidelite: programme Odoo + %s cartes synchronisees (plafond boisson %.2f EUR).",
        len(clients),
        company.refuge_loyalty_free_drink_max_price,
    )
