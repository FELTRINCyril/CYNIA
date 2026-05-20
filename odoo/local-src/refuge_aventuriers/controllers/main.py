from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request
from werkzeug.utils import redirect as werkzeug_redirect

# Methodes exposées aux visiteurs (auth=public) via /refuge/api/call
_REFUGE_PUBLIC_METHODS = frozenset(
    {
        "get_app_payload",
        "get_session_context",
        "get_menu_data",
        "create_table_order",
        "get_loyalty_options",
        "register_client",
    }
)

# Methodes reservees aux utilisateurs connectes (app OWL autonome /refuge/app)
_REFUGE_AUTH_METHODS = frozenset(
    {
        "set_order_state",
        "validate_shift",
        "save_shift",
        "delete_shift",
        "generate_planning_week",
        "apply_client_generated_planning",
        "cycle_planning_proposal",
        "validate_planning_week",
        "apply_template_to_week",
        "save_week_as_default_template",
        "update_staff_profile",
        "change_staff_password",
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
        if request.db and not session_info.get("db"):
            session_info["db"] = request.db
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

    # /web/login : laisse le controleur standard Odoo (POS, backend).
    # Login Refuge custom : / et /refuge/login uniquement.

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
        service = request.env["refuge.app.service"]
        if method in _REFUGE_PUBLIC_METHODS:
            return getattr(service, method)(*(args or []), **(kwargs or {}))
        if method in _REFUGE_AUTH_METHODS:
            if request.env.user._is_public():
                raise AccessError("Connexion requise.")
            return getattr(service, method)(*(args or []), **(kwargs or {}))
        raise AccessError("Methode non autorisee.")

    @http.route("/refuge/menu/<string:token>", type="http", auth="public", website=True)
    def refuge_menu(self, token, **kwargs):
        return request.redirect(f"/refuge/app?table={token}")

    @http.route("/refuge/menu/data/<string:token>", type="json", auth="public", website=True, csrf=False)
    def refuge_menu_data(self, token):
        return request.env["refuge.app.service"].get_menu_data(token)

    @http.route("/refuge/order/create", type="json", auth="public", website=True, csrf=False)
    def refuge_create_order(
        self,
        token,
        customer_name,
        note,
        lines,
        loyalty_reward_code=None,
        loyalty_free_product_id=None,
        loyalty_selections=None,
    ):
        return request.env["refuge.app.service"].create_table_order(
            token,
            lines,
            note=note,
            customer_name=customer_name,
            loyalty_reward_code=loyalty_reward_code,
            loyalty_free_product_id=loyalty_free_product_id,
            loyalty_selections=loyalty_selections,
        )
