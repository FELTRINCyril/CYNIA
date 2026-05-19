from odoo import api, fields, models


class RefugeServiceOrder(models.Model):
    _name = "refuge.service.order"
    _description = "Commande de service Refuge"
    _inherit = ["mail.thread"]
    _order = "create_date desc, id desc"

    name = fields.Char(required=True, copy=False, default="New")
    source = fields.Selection([("table", "Table"), ("pos", "POS")], required=True, default="table")
    state = fields.Selection(
        [
            ("pending", "En attente"),
            ("preparing", "En preparation"),
            ("ready", "Prete"),
            ("cancelled", "Annulee"),
        ],
        default="pending",
        tracking=True,
    )
    table_id = fields.Many2one("refuge.table")
    customer_name = fields.Char("Nom client")
    note = fields.Text("Note")
    partner_id = fields.Many2one("res.partner")
    pos_order_id = fields.Many2one("pos.order")
    pos_sync_state = fields.Selection(
        [
            ("pending", "A synchroniser POS"),
            ("synced", "Synchronisee POS"),
            ("blocked", "Bloquee POS"),
        ],
        default="pending",
        tracking=True,
    )
    pos_sync_note = fields.Char("Note sync POS")
    order_datetime = fields.Datetime(default=fields.Datetime.now, required=True)
    amount_total = fields.Float("Total", digits="Product Price", compute="_compute_amount_total", store=True)
    line_ids = fields.One2many("refuge.service.order.line", "order_id")

    @api.depends("line_ids.subtotal")
    def _compute_amount_total(self):
        for order in self:
            order.amount_total = sum(order.line_ids.mapped("subtotal"))

    @api.model_create_multi
    def create(self, vals_list):
        sequence = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = sequence.next_by_code("refuge.service.order") or "New"
        orders = super().create(vals_list)
        table_orders = orders.filtered(lambda o: o.source == "table")
        table_orders._sync_table_orders_to_pos()
        return orders

    def action_set_preparing(self):
        self.write({"state": "preparing"})

    def action_set_ready(self):
        self.filtered(lambda o: o.source == "table")._sync_table_orders_to_pos()
        self.write({"state": "ready"})

    def action_cancel(self):
        self.write({"state": "cancelled"})

    def action_sync_to_pos(self):
        self._sync_table_orders_to_pos()

    def _sync_table_orders_to_pos(self):
        for order in self.filtered(lambda o: o.source == "table" and not o.pos_order_id and o.line_ids):
            session = self._get_or_create_pos_session()
            if not session:
                order.write(
                    {
                        "pos_sync_state": "blocked",
                        "pos_sync_note": "Impossible de creer/ouvrir une session POS automatiquement.",
                    }
                )
                continue

            amount_total = sum(order.line_ids.mapped("subtotal"))
            sequence_number = session.sequence_number
            pos_reference, _uid = self.env["pos.order"]._refuge_build_pos_reference(
                session, sequence_number
            )
            pos_order = self.env["pos.order"].create(
                {
                    "name": pos_reference,
                    "pos_reference": pos_reference,
                    "sequence_number": sequence_number,
                    "session_id": session.id,
                    "company_id": session.company_id.id,
                    "partner_id": order.partner_id.id,
                    "amount_total": amount_total,
                    "amount_tax": 0.0,
                    "amount_paid": 0.0,
                    "amount_return": 0.0,
                    "lines": [
                        (
                            0,
                            0,
                            {
                                "product_id": line.product_id.id,
                                "name": line.product_id.display_name,
                                "qty": line.qty,
                                "price_unit": line.price_unit,
                                "price_subtotal": line.subtotal,
                                "price_subtotal_incl": line.subtotal,
                            },
                        )
                        for line in order.line_ids
                    ],
                }
            )
            session.sudo().write({"sequence_number": sequence_number + 1})
            order.write(
                {
                    "pos_order_id": pos_order.id,
                    "pos_sync_state": "synced",
                    "pos_sync_note": "Commande table synchronisee vers POS.",
                }
            )

    def _get_or_create_pos_session(self):
        session = self.env["pos.session"].search(
            [("state", "in", ["opening_control", "opened"])],
            order="id desc",
            limit=1,
        )
        if session:
            return session
        config = self.env["pos.config"].search([("name", "=", "Refuge des Aventuriers")], limit=1)
        if not config:
            config = self.env["pos.config"].search([], limit=1)
        if not config:
            return False
        try:
            session = self.env["pos.session"].create({"config_id": config.id, "user_id": self.env.user.id})
            session.action_pos_session_open()
            return session
        except Exception:
            return False


class RefugeServiceOrderLine(models.Model):
    _name = "refuge.service.order.line"
    _description = "Ligne de commande Refuge"
    _order = "id"

    order_id = fields.Many2one("refuge.service.order", required=True, ondelete="cascade")
    product_id = fields.Many2one("product.product", required=True)
    qty = fields.Float(default=1.0, required=True)
    price_unit = fields.Float(required=True, digits="Product Price")
    subtotal = fields.Float(compute="_compute_subtotal", store=True, digits="Product Price")

    @api.depends("qty", "price_unit")
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.price_unit
