import os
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
    restaurant_table_id = fields.Many2one(
        "restaurant.table",
        string="Table POS",
        copy=False,
        ondelete="set null",
    )
    public_url = fields.Char(compute="_compute_public_links")
    qr_code_url = fields.Char(compute="_compute_public_links")

    @api.model_create_multi
    def create(self, vals_list):
        tables = super().create(vals_list)
        tables._sync_pos_restaurant_tables()
        return tables

    def write(self, vals):
        res = super().write(vals)
        if any(key in vals for key in ("name", "seats", "active", "sequence")):
            self._sync_pos_restaurant_tables()
        return res

    def _sync_pos_restaurant_tables(self):
        config = self.env["pos.config"].sudo().search([("name", "=", "Refuge des Aventuriers")], limit=1)
        if config:
            self.env["refuge.setup.service"].sudo()._ensure_pos_restaurant_tables(config)

    @api.depends("token")
    def _compute_public_links(self):
        base_url = self._get_public_base_url()
        for table in self:
            app_url = f"{base_url}/refuge/app?table={table.token}"
            table.public_url = app_url
            table.qr_code_url = (
                f"{base_url}/report/barcode/?barcode_type=QR"
                f"&value={quote(app_url)}&width=220&height=220"
            )

    @api.model
    def _get_public_base_url(self):
        params = self.env["ir.config_parameter"].sudo()
        candidates = [
            os.environ.get("REFUGE_PUBLIC_BASE_URL", "").strip(),
            params.get_param("refuge_aventuriers.public_base_url") or "",
            params.get_param("web.base.url") or "",
            "http://localhost:8071",
        ]
        base_url = next((url for url in candidates if url), "http://localhost:8071")
        return self._normalize_public_base_url(base_url)

    @api.model
    def _normalize_public_base_url(self, base_url):
        base_url = (base_url or "").strip().rstrip("/")
        base_url = (
            base_url.replace("://localhost:8069", "://localhost:8071")
            .replace("://127.0.0.1:8069", "://127.0.0.1:8071")
        )
        if "localhost" in base_url or "127.0.0.1" in base_url:
            env_url = os.environ.get("REFUGE_PUBLIC_BASE_URL", "").strip()
            if env_url:
                return env_url.rstrip("/")
        return base_url
