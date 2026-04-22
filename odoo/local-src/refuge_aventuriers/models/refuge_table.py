import secrets
from urllib.parse import quote

from odoo import api, fields, models


class RefugeTable(models.Model):
    _name = "refuge.table"
    _description = "Table du Refuge"
    _order = "sequence, name"

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    token = fields.Char(required=True, copy=False, default=lambda self: secrets.token_urlsafe(12))
    active = fields.Boolean(default=True)
    seats = fields.Integer(default=4)
    note = fields.Char()
    public_url = fields.Char(compute="_compute_public_links")
    qr_code_url = fields.Char(compute="_compute_public_links")

    @api.depends("token")
    def _compute_public_links(self):
        base_url = self._get_public_base_url()
        for table in self:
            table.public_url = f"{base_url}/refuge/menu/{table.token}"
            table.qr_code_url = f"/report/barcode/?barcode_type=QR&value={quote(table.public_url or '')}"

    def _get_public_base_url(self):
        params = self.env["ir.config_parameter"].sudo()
        base_url = (
            params.get_param("refuge_aventuriers.public_base_url")
            or params.get_param("web.base.url")
            or "http://localhost:8071"
        )
        return (
            base_url.replace("://localhost:8069", "://localhost:8071")
            .replace("://127.0.0.1:8069", "://127.0.0.1:8071")
            .rstrip("/")
        )
