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
        return super().create(vals_list)

    def action_set_preparing(self):
        self.write({"state": "preparing"})

    def action_set_ready(self):
        self.write({"state": "ready"})

    def action_cancel(self):
        self.write({"state": "cancelled"})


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
