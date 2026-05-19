# pylint: disable=invalid-name
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute(
        """
        UPDATE pos_order
           SET refuge_preparation_state = 'done'
         WHERE state IN ('paid', 'done', 'invoiced')
           AND refuge_preparation_state NOT IN ('cancelled', 'done')
        """
    )
    _logger.info("Refuge: %s commandes payees marquees terminees.", cr.rowcount)

    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    pos_group = env.ref("point_of_sale.group_pos_user", raise_if_not_found=False)
    barman_group = env.ref("refuge_aventuriers.group_refuge_barman", raise_if_not_found=False)
    manager_group = env.ref("refuge_aventuriers.group_refuge_manager", raise_if_not_found=False)
    if not pos_group:
        return
    employee_users = env["hr.employee"].sudo().search([("user_id", "!=", False)]).mapped("user_id")
    group_ids = [g.id for g in (barman_group, manager_group) if g]
    users = employee_users
    if group_ids:
        users |= env["res.users"].sudo().search([("groups_id", "in", group_ids)])
    for user in users:
        if pos_group not in user.groups_id:
            user.write({"groups_id": [(4, pos_group.id)]})
    _logger.info("Refuge: acces POS verifie pour %s utilisateurs.", len(users))
