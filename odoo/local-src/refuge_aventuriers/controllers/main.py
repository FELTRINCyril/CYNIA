from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request

# Methodes exposées aux visiteurs (auth=public) via /refuge/api/call
_REFUGE_PUBLIC_METHODS = frozenset(
    {
        "get_app_payload",
        "get_session_context",
        "get_menu_data",
        "create_table_order",
        "register_client",
    }
)


class RefugeControllers(http.Controller):
    def _is_refuge_user_connected(self):
        user = request.env.user
        return bool(user and not user._is_public())

    def _render_login_page(self, debug=False):
        try:
            session_info = request.env["ir.http"].session_info()
        except Exception:
            session_info = {"uid": False}
        response = request.render(
            "refuge_aventuriers.refuge_login_index",
            {
                "session_info": session_info,
                "login_number": 0,
                "debug": debug,
            },
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @http.route("/", type="http", auth="public", priority=100)
    def refuge_home(self, debug=False, **kwargs):
        if self._is_refuge_user_connected():
            return request.redirect("/refuge/app")
        return self._render_login_page(debug=debug)

    @http.route("/refuge/login", type="http", auth="public")
    def refuge_login(self, debug=False, **kwargs):
        if self._is_refuge_user_connected():
            return request.redirect("/refuge/app")
        return self._render_login_page(debug=debug)

    @http.route("/refuge/app", type="http", auth="public")
    def refuge_app(self, debug=False, table=False, **kwargs):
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
                "table_token": table or "",
            },
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @http.route("/refuge/api/call", type="json", auth="public", csrf=False)
    def refuge_api_call(self, method, args=None, kwargs=None):
        """Pont JSON pour l'app OWL sans passer par call_kw (auth=user)."""
        if method not in _REFUGE_PUBLIC_METHODS:
            raise AccessError("Methode non autorisee.")
        service = request.env["refuge.app.service"]
        return getattr(service, method)(*(args or []), **(kwargs or {}))

    @http.route("/refuge/menu/<string:token>", type="http", auth="public", website=True)
    def refuge_menu(self, token, **kwargs):
        return request.redirect(f"/refuge/app?table={token}")

    @http.route("/refuge/menu/data/<string:token>", type="json", auth="public", website=True, csrf=False)
    def refuge_menu_data(self, token):
        return request.env["refuge.app.service"].get_menu_data(token)

    @http.route("/refuge/order/create", type="json", auth="public", website=True, csrf=False)
    def refuge_create_order(self, token, customer_name, note, lines):
        return request.env["refuge.app.service"].create_table_order(
            token, lines, note=note, customer_name=customer_name
        )
