from odoo import http
from odoo.http import request


class RefugeControllers(http.Controller):
    @http.route("/refuge/app", type="http", auth="user")
    def refuge_app(self, debug=False, **kwargs):
        try:
            session_info = request.env["ir.http"].session_info()
        except Exception:
            session_info = {"uid": False}
        response = request.render(
            "refuge_aventuriers.refuge_app_index",
            {
                "session_info": session_info,
                "login_number": 0,
                "debug": debug,
            },
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @http.route("/refuge/menu/<string:token>", type="http", auth="public", website=True)
    def refuge_menu(self, token, **kwargs):
        table = request.env["refuge.table"].sudo().search([("token", "=", token), ("active", "=", True)], limit=1)
        values = {
            "table": table,
        }
        return request.render("refuge_aventuriers.refuge_menu_page", values)

    @http.route("/refuge/menu/data/<string:token>", type="json", auth="public", website=True, csrf=False)
    def refuge_menu_data(self, token):
        table = request.env["refuge.table"].sudo().search([("token", "=", token), ("active", "=", True)], limit=1)
        products = request.env["product.product"].sudo().search(
            [
                ("available_in_pos", "=", True),
                ("product_tmpl_id.refuge_available_on_table", "=", True),
                ("sale_ok", "=", True),
            ],
            order="pos_categ_ids, name",
        )
        grouped = {}
        for product in products:
            category = product.pos_categ_ids[:1].name if product.pos_categ_ids else "Menu"
            grouped.setdefault(category, [])
            grouped[category].append(
                {
                    "id": product.id,
                    "name": product.display_name,
                    "price": product.lst_price,
                    "description": product.description_sale or "",
                }
            )
        return {
            "table": {"id": table.id, "name": table.name} if table else None,
            "categories": [{"name": name, "products": items} for name, items in grouped.items()],
        }

    @http.route("/refuge/order/create", type="json", auth="public", website=True, csrf=False)
    def refuge_create_order(self, token, customer_name, note, lines):
        table = request.env["refuge.table"].sudo().search([("token", "=", token), ("active", "=", True)], limit=1)
        product_ids = [line["product_id"] for line in lines]
        products = request.env["product.product"].sudo().browse(product_ids)
        mapped = {product.id: product for product in products}
        order = request.env["refuge.service.order"].sudo().create(
            {
                "source": "table",
                "state": "pending",
                "table_id": table.id,
                "customer_name": customer_name or False,
                "note": note or False,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": line["product_id"],
                            "qty": line["qty"],
                            "price_unit": mapped[line["product_id"]].lst_price,
                        },
                    )
                    for line in lines
                    if mapped.get(line["product_id"])
                ],
            }
        )
        return {"success": True, "order_name": order.name}
