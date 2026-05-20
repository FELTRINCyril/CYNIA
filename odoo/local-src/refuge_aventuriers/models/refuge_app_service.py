import random
import re
from collections import defaultdict
from urllib.parse import quote
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessDenied, AccessError, UserError
from odoo.tools import html2plaintext


class RefugeAppService(models.AbstractModel):
    _name = "refuge.app.service"
    _description = "Service applicatif OWL Refuge"

    # ─── Rôles & session ─────────────────────────────────────────────────────

    @api.model
    def get_session_context(self):
        user = self.env.user
        role = self._get_app_role()
        partner = user.partner_id if user and not user._is_public() else self.env["res.partner"]
        profile = False
        if role == "client" and partner:
            profile = {
                "id": partner.id,
                "name": partner.name,
                "email": partner.email or "",
                "phone": partner.phone or "",
                "points": partner.refuge_get_loyalty_points(),
                "status": partner.refuge_loyalty_status or "",
                "total_spent": partner.refuge_total_spent,
                "orders": self._get_partner_order_history(partner),
            }
        employee = False
        staff_profile = False
        if user and not user._is_public():
            employee = self.env["hr.employee"].sudo().search([("user_id", "=", user.id)], limit=1)
            if role in ("employee", "admin"):
                staff_profile = self._serialize_staff_profile(employee, user)
        return {
            "uid": user.id if user and not user._is_public() else False,
            "role": role,
            "name": user.name if user and not user._is_public() else False,
            "login": user.login if user and not user._is_public() else False,
            "employee_id": employee.id if employee else False,
            "profile": profile,
            "staff_profile": staff_profile,
            "is_public": user._is_public() if user else True,
        }

    @api.model
    def _get_app_role(self):
        user = self.env.user
        if not user or user._is_public():
            return "guest"
        if user.has_group("refuge_aventuriers.group_refuge_manager") or user.has_group("base.group_system"):
            return "admin"
        if user.has_group("base.group_user") and not user.has_group("base.group_portal"):
            return "employee"
        if user.has_group("base.group_portal") or user.has_group("refuge_aventuriers.group_refuge_client"):
            return "client"
        return "guest"

    @api.model
    def register_client(self, name, email, password, phone=False):
        self._check_public_only()
        email = (email or "").strip().lower()
        if not name or not email or not password:
            raise UserError(_("Nom, email et mot de passe sont obligatoires."))
        if self.env["res.users"].sudo().search([("login", "=", email)], limit=1):
            raise UserError(_("Cet email est deja utilise."))
        partner = self.env["res.partner"].sudo().create(
            {
                "name": name.strip(),
                "email": email,
                "phone": phone or False,
                "refuge_partner_type": "client",
            }
        )
        groups = [
            self.env.ref("base.group_portal").id,
            self.env.ref("refuge_aventuriers.group_refuge_client").id,
        ]
        self.env["res.users"].sudo().create(
            {
                "name": name.strip(),
                "login": email,
                "email": email,
                "password": password,
                "partner_id": partner.id,
                "groups_id": [(6, 0, groups)],
            }
        )
        return {"success": True}

    @api.model
    def _check_public_only(self):
        if self.env.user and not self.env.user._is_public():
            raise UserError(_("Vous etes deja connecte."))

    @api.model
    def _product_label(self, product):
        """Nom affiché sans la référence interne [CODE]."""
        name = product.name or product.display_name or ""
        cleaned = re.sub(r"^\[[^\]]+\]\s*", "", name).strip()
        return cleaned or name

    @api.model
    def _plain_text(self, html_content):
        if not html_content:
            return ""
        text = html2plaintext(html_content)
        return re.sub(r"\s+", " ", text).strip()

    @api.model
    def _get_partner_order_history(self, partner, limit=25):
        orders = self.env["pos.order"].sudo().search(
            [("partner_id", "=", partner.id), ("state", "!=", "cancel")],
            order="date_order desc, id desc",
            limit=limit,
        )
        return [self._serialize_order(order) for order in orders]

    # ─── Payload principal ───────────────────────────────────────────────────

    @api.model
    def get_app_payload(self, week_start=False):
        role = self._get_app_role()
        week_start = self._normalize_week_start(week_start)
        week = self._ensure_week(week_start)
        session = self.get_session_context()

        if role == "guest":
            return self._payload_guest(week, week_start, session)
        if role == "client":
            return self._payload_client(week, week_start, session)
        if role == "employee":
            return self._payload_employee(week, week_start, session)
        return self._payload_admin(week, week_start, session)

    def _payload_guest(self, week, week_start, session):
        tables = self.env["refuge.table"].sudo().search([("active", "=", True)], order="sequence, name")
        return {
            "generated_at": fields.Datetime.now().isoformat(),
            "session": session,
            "role": "guest",
            "calendar_week_start": fields.Date.to_string(week_start),
            "active_week_id": week.id,
            "current_week": self._serialize_week(week),
            "tables": self._serialize_tables(tables),
            "orders": [],
            "products": [],
            "customers": [],
            "suppliers": [],
            "employees": [],
            "shifts": [],
            "opening_slots": [],
            "weeks": [],
            "stats": {},
        }

    def _payload_client(self, week, week_start, session):
        base = self._payload_guest(week, week_start, session)
        base["role"] = "client"
        return base

    def _payload_employee(self, week, week_start, session):
        return self._build_staff_payload(week, week_start, session, role="employee", include_stock=False, include_customers=False)

    def _payload_admin(self, week, week_start, session):
        return self._build_staff_payload(week, week_start, session, role="admin", include_stock=True, include_customers=True)

    def _build_staff_payload(self, week, week_start, session, role, include_stock, include_customers):
        orders = self.env["pos.order"].sudo().search(
            self.env["pos.order"]._refuge_kitchen_domain(),
            order="date_order desc, id desc",
            limit=40,
        )
        tables = self.env["refuge.table"].sudo().search([], order="sequence, name")
        employees = self.env["hr.employee"].sudo().search_refuge_plannable()
        shifts = self._shifts_for_week(week)
        opening_slots = self.env.company.refuge_opening_slot_ids.sorted(key=lambda slot: (int(slot.weekday), slot.start_hour))

        active_order_counts = {
            row["refuge_table_id"][0]: row["refuge_table_id_count"]
            for row in self.env["pos.order"].sudo().read_group(
                self.env["pos.order"]._refuge_kitchen_domain()
                + [("refuge_table_id", "!=", False)],
                ["refuge_table_id"],
                ["refuge_table_id"],
            )
            if row.get("refuge_table_id")
        }

        employee_shift_hours = defaultdict(float)
        employee_shift_count = defaultdict(int)
        for shift in shifts:
            employee_shift_hours[shift.employee_id.id] += shift.duration
            employee_shift_count[shift.employee_id.id] += 1

        products = []
        low_stock_count = 0
        suppliers = []
        customers = []
        if include_stock:
            products = self.env["product.template"].sudo().search(
                [("default_code", "!=", "REFUGE_LOYALTY_REWARD")],
                order="refuge_menu_category, name",
                limit=120,
            )
            low_stock_count = len(
                products.filtered(
                    lambda product: product.refuge_stock_minimum > 0
                    and product.qty_available <= product.refuge_stock_minimum
                )
            )
            suppliers = self.env["res.partner"].sudo().search(
                [("refuge_partner_type", "=", "supplier")],
                order="name asc",
                limit=30,
            )
        if include_customers:
            customers = self.env["res.partner"].sudo().search(
                [("refuge_partner_type", "=", "client")],
                order="refuge_loyalty_points desc, refuge_total_spent desc, name asc",
                limit=40,
            )

        supplier_product_counts = defaultdict(int)
        if include_stock:
            for template in self.env["product.template"].sudo().search([("seller_ids", "!=", False)]):
                for seller in template.seller_ids:
                    supplier_product_counts[seller.partner_id.id] += 1

        return {
            "generated_at": fields.Datetime.now().isoformat(),
            "session": session,
            "role": role,
            "calendar_week_start": fields.Date.to_string(week_start),
            "active_week_id": week.id,
            "stats": {
                "pending_orders": len(orders.filtered(lambda order: order.refuge_preparation_state == "pending")),
                "preparing_orders": len(orders.filtered(lambda order: order.refuge_preparation_state == "preparing")),
                "ready_orders": len(orders.filtered(lambda order: order.refuge_preparation_state == "ready")),
                "active_tables": len(tables.filtered("active")),
                "low_stock_products": low_stock_count,
                "loyalty_clients": len(customers.filtered(lambda partner: partner.refuge_loyalty_points >= 50))
                if include_customers
                else 0,
                "supplier_count": len(suppliers),
                "employee_count": len(employees),
            },
            "current_week": self._serialize_week(week),
            "opening_slots": [
                {
                    "id": slot.id,
                    "weekday": int(slot.weekday),
                    "label": slot.label,
                    "start_hour": slot.start_hour,
                    "end_hour": slot.end_hour,
                }
                for slot in opening_slots
            ],
            "orders": [self._serialize_order(order) for order in orders],
            "tables": self._serialize_tables(tables, active_order_counts),
            "products": [
                {
                    "id": product.id,
                    "name": product.name,
                    "code": product.default_code or "",
                    "category": product.refuge_menu_category or "autre",
                    "price": product.list_price,
                    "standard_cost": product.standard_price,
                    "dynamic_cost": product.refuge_dynamic_cost,
                    "qty_available": product.qty_available,
                    "virtual_available": product.virtual_available,
                    "minimum_stock": product.refuge_stock_minimum,
                    "low_stock": bool(
                        product.refuge_stock_minimum > 0 and product.qty_available <= product.refuge_stock_minimum
                    ),
                    "is_ingredient": product.refuge_is_ingredient,
                    "available_on_table": product.refuge_available_on_table,
                }
                for product in products
            ],
            "customers": [
                {
                    "id": partner.id,
                    "name": partner.name,
                    "email": partner.email or "",
                    "phone": partner.phone or "",
                    "points": partner.refuge_get_loyalty_points(),
                    "status": partner.refuge_loyalty_status or "",
                    "total_spent": partner.refuge_total_spent,
                    "last_activity": partner.refuge_loyalty_last_activity.isoformat()
                    if partner.refuge_loyalty_last_activity
                    else False,
                    "notes": self._plain_text(partner.comment),
                }
                for partner in customers
            ],
            "suppliers": [
                {
                    "id": supplier.id,
                    "name": supplier.name,
                    "email": supplier.email or "",
                    "phone": supplier.phone or "",
                    "city": supplier.city or "",
                    "notes": self._plain_text(supplier.comment),
                    "product_count": supplier_product_counts.get(supplier.id, 0),
                }
                for supplier in suppliers
            ],
            "employees": [
                self._serialize_employee(employee, employee_shift_hours, employee_shift_count) for employee in employees
            ],
            "shifts": [
                {
                    "id": shift.id,
                    "week_id": shift.week_id.id,
                    "date": shift.date.isoformat() if shift.date else False,
                    "employee_id": shift.employee_id.id,
                    "employee_name": shift.employee_id.name,
                    "role": shift.role,
                    "start_hour": shift.start_hour,
                    "end_hour": shift.end_hour,
                    "duration": shift.duration,
                    "state": shift.state,
                }
                for shift in shifts.sorted(lambda s: (s.date, s.start_hour, s.employee_id.name))
            ],
            "weeks": [],
        }

    # ─── Menu & commandes table ────────────────────────────────────────────────

    @api.model
    def get_menu_data(self, token):
        table = self._get_table_by_token(token)
        products = self.env["product.product"].sudo().search(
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
                    "name": self._product_label(product),
                    "price": product.lst_price,
                    "description": product.description_sale or "",
                }
            )
        return {
            "table": {"id": table.id, "name": table.name, "token": table.token},
            "categories": [{"name": name, "products": items} for name, items in grouped.items()],
        }

    @api.model
    def create_table_order(
        self,
        token,
        lines,
        note=False,
        customer_name=False,
        loyalty_reward_code=False,
        loyalty_free_product_id=False,
        loyalty_selections=False,
    ):
        table = self._get_table_by_token(token)
        role = self._get_app_role()
        partner = False
        if role == "client" and not self.env.user._is_public():
            partner = self.env.user.partner_id
            customer_name = partner.name
        if (loyalty_selections or loyalty_reward_code) and not partner:
            raise UserError(_("Connexion client requise pour utiliser la fidelite."))
        order = self.env["pos.order"].sudo().refuge_create_table_order(
            table,
            lines,
            partner=partner,
            customer_name=customer_name,
            note=note,
            loyalty_reward_code=loyalty_reward_code or False,
            loyalty_free_product_id=loyalty_free_product_id or False,
            loyalty_selections=loyalty_selections or False,
        )
        result = {"success": True, "order_name": order.pos_reference or order.name}
        if partner:
            result["loyalty_points"] = partner.refuge_get_loyalty_points()
        return result

    @api.model
    def get_loyalty_options(self, lines):
        """Options de recompense pour le panier courant (client connecte)."""
        if self._get_app_role() != "client" or self.env.user._is_public():
            return {"points": 0, "cart_eligible_drinks": [], "discount_options": []}
        partner = self.env.user.partner_id
        payload = partner.refuge_loyalty_get_options_payload(lines)
        payload["status"] = partner.refuge_loyalty_status or ""
        return payload

    def _get_table_by_token(self, token):
        table = self.env["refuge.table"].sudo().search([("token", "=", token), ("active", "=", True)], limit=1)
        if not table:
            raise UserError(_("Table introuvable ou inactive."))
        return table

    # ─── Calendrier ──────────────────────────────────────────────────────────

    @api.model
    def set_order_state(self, order_id, target_state):
        if self._get_app_role() not in ("employee", "admin"):
            raise AccessError(_("Acces refuse."))
        order = self.env["pos.order"].sudo().browse(order_id).exists()
        if not order:
            return False
        order.refuge_set_preparation_state(target_state)
        return True

    @api.model
    def _normalize_week_start(self, week_start=False):
        if week_start:
            if isinstance(week_start, str):
                return fields.Date.from_string(week_start.split("T")[0])
            return week_start
        today = fields.Date.today()
        return today - timedelta(days=today.weekday())

    @api.model
    def _ensure_week(self, week_start):
        week_model = self.env["refuge.schedule.week"].sudo()
        week = week_model.search([("week_start", "=", week_start)], limit=1)
        if not week:
            week = week_model.create(
                {
                    "name": _("Semaine du %s") % week_start,
                    "week_start": week_start,
                    "state": "draft",
                }
            )
        if not week.customized and not week.shift_ids:
            week._apply_company_template()
        if self._get_app_role() == "admin":
            week._purge_non_plannable_shifts()
        return week

    @api.model
    def _check_staff_role(self):
        if self._get_app_role() not in ("employee", "admin"):
            raise AccessError(_("Acces reserve aux employes et administrateurs."))

    @api.model
    def _check_planning_admin_role(self):
        if self._get_app_role() != "admin":
            raise AccessError(_("Seuls les administrateurs peuvent modifier le planning."))

    @api.model
    def validate_shift(self, values, shift_id=False):
        self._check_staff_role()
        return self.env["refuge.schedule.shift"].validate_shift_planning(values, shift_id)

    @api.model
    def save_shift(self, values, shift_id=False):
        self._check_planning_admin_role()
        validation = self.validate_shift(values, shift_id=shift_id)
        if not validation.get("ok"):
            raise UserError(validation.get("message") or _("Shift invalide."))
        week = self.env["refuge.schedule.week"].sudo().browse(values.get("week_id"))
        if week:
            week.write({"customized": True})
        Shift = self.env["refuge.schedule.shift"].sudo()
        payload = {
            "week_id": values["week_id"],
            "employee_id": values["employee_id"],
            "role": values.get("role") or "Equipe",
            "date": values["date"],
            "start_hour": float(values["start_hour"]),
            "end_hour": float(values["end_hour"]),
            "state": values.get("state") or "proposed",
        }
        if shift_id:
            shift = Shift.browse(shift_id).exists()
            if shift:
                shift.write(payload)
                return {"id": shift.id}
        new_shift = Shift.create(payload)
        return {"id": new_shift.id}

    @api.model
    def delete_shift(self, shift_id):
        self._check_planning_admin_role()
        shift = self.env["refuge.schedule.shift"].sudo().browse(shift_id).exists()
        if not shift:
            return False
        if shift.week_id:
            shift.week_id.write({"customized": True})
        shift.unlink()
        return True

    @api.model
    def _get_own_employee(self):
        self._check_staff_role()
        employee = self.env["hr.employee"].sudo().search([("user_id", "=", self.env.user.id)], limit=1)
        if not employee:
            raise UserError(_("Aucun employe associe a ce compte utilisateur."))
        return employee

    @api.model
    def _serialize_staff_profile(self, employee, user):
        first_name = ""
        last_name = ""
        if employee:
            first_name = (employee.refuge_first_name or "").strip()
            last_name = (employee.refuge_last_name or "").strip()
            if not first_name and not last_name and employee.name:
                parts = employee.name.strip().split(None, 1)
                first_name = parts[0] if parts else ""
                last_name = parts[1] if len(parts) > 1 else ""
        return {
            "employee_id": employee.id if employee else False,
            "first_name": first_name,
            "last_name": last_name,
            "email": (
                (employee.refuge_email or employee.work_email or "")
                if employee
                else (user.email or user.login or "")
            ),
            "private_phone": (employee.private_phone or "") if employee else "",
            "job_label": employee.job_id.name if employee and employee.job_id else "",
            "preferred_start": float(employee.refuge_preferred_start) if employee else 10.0,
            "preferred_end": float(employee.refuge_preferred_end) if employee else 18.0,
            "preferred_ends_next_day": bool(employee.refuge_preferred_ends_next_day) if employee else False,
            "preferred_hours": (employee.refuge_preferred_hours or "") if employee else "",
        }

    @api.model
    def update_staff_profile(
        self,
        first_name,
        last_name,
        email,
        private_phone=False,
        preferred_start=10.0,
        preferred_end=18.0,
        preferred_ends_next_day=False,
    ):
        """Met a jour le profil de l'employe connecte (coordonnees + horaires preferes)."""
        self._check_staff_role()
        employee = self._get_own_employee()
        user = self.env.user

        first_name = (first_name or "").strip()
        last_name = (last_name or "").strip()
        email = (email or "").strip().lower()
        private_phone = (private_phone or "").strip()

        if not first_name or not last_name:
            raise UserError(_("Prenom et nom sont obligatoires."))
        if not email:
            raise UserError(_("L'email est obligatoire."))

        duplicate = self.env["res.users"].sudo().search(
            [("login", "=", email), ("id", "!=", user.id)],
            limit=1,
        )
        if duplicate:
            raise UserError(_("Cet email est deja utilise par un autre compte."))

        full_name = f"{first_name} {last_name}"
        employee.write(
            {
                "refuge_first_name": first_name,
                "refuge_last_name": last_name,
                "name": full_name,
                "refuge_email": email,
                "work_email": email,
                "private_phone": private_phone or False,
                "refuge_preferred_start": float(preferred_start),
                "refuge_preferred_end": float(preferred_end),
                "refuge_preferred_ends_next_day": bool(preferred_ends_next_day),
            }
        )

        user_vals = {"name": full_name, "email": email}
        if user.login != email:
            user_vals["login"] = email
        user.sudo().write(user_vals)
        return True

    @api.model
    def change_staff_password(self, current_password, new_password, new_password_confirm):
        """Change le mot de passe de l'utilisateur connecte."""
        self._check_staff_role()
        if not current_password:
            raise UserError(_("Indiquez votre mot de passe actuel."))
        if not new_password:
            raise UserError(_("Indiquez un nouveau mot de passe."))
        if new_password != new_password_confirm:
            raise UserError(_("Les nouveaux mots de passe ne correspondent pas."))
        if len(new_password) < 8:
            raise UserError(_("Le nouveau mot de passe doit contenir au moins 8 caracteres."))
        try:
            self.env["res.users"].change_password(current_password, new_password)
        except AccessDenied:
            raise UserError(_("Mot de passe actuel incorrect.")) from None
        return True

    @api.model
    def update_employee_preferences(
        self,
        preferred_start,
        preferred_end,
        preferred_ends_next_day=False,
        employee_id=False,
    ):
        """Compatibilite : delegue vers update_staff_profile pour l'utilisateur connecte."""
        self._check_staff_role()
        role = self._get_app_role()
        session = self.get_session_context()
        target_id = employee_id or session.get("employee_id")
        if role == "employee" and int(target_id or 0) != int(session.get("employee_id") or 0):
            raise AccessError(_("Vous ne pouvez modifier que vos propres horaires preferes."))
        profile = self._serialize_staff_profile(self._get_own_employee(), self.env.user)
        return self.update_staff_profile(
            profile["first_name"],
            profile["last_name"],
            profile["email"],
            profile["private_phone"],
            preferred_start=preferred_start,
            preferred_end=preferred_end,
            preferred_ends_next_day=preferred_ends_next_day,
        )

    @api.model
    def generate_planning_week(self, week_start):
        """Genere cote serveur (meme algorithme glouton SAE que planning_generator.js)."""
        self._check_planning_admin_role()
        week = self._ensure_week(self._normalize_week_start(week_start))
        week.action_generate_proposal()
        week.write({"customized": True})
        return self._planning_generation_result(week)

    @api.model
    def apply_client_generated_planning(self, week_start, variants):
        """Enregistre les plannings calcules par l'app OWL (planning_generator.js)."""
        self._check_planning_admin_role()
        week = self._ensure_week(self._normalize_week_start(week_start))
        week._purge_non_plannable_shifts()
        if not variants:
            raise UserError(_("Aucune proposition de planning recue."))

        alternatives = []
        opening_count = len(week._get_company_opening_slots())
        for index, variant in enumerate(variants, start=1):
            assignments = variant.get("assignments") or []
            if not assignments or len(assignments) < opening_count:
                continue
            uncovered = float(variant.get("uncovered_hours") or 0.0)
            alternatives.append(
                {
                    "label": _("Proposition %(num)s") % {"num": index},
                    "is_reference": False,
                    "score": 0.0,
                    "assignments": assignments,
                    "warnings": variant.get("unassigned") or [],
                    "uncovered_hours": uncovered,
                    "hours_by_employee": {},
                }
            )
        if not alternatives:
            raise UserError(
                _(
                    "Impossible de generer un planning : verifiez les disponibilites (O/X/~) "
                    "et les contraintes (24 h/sem., 10 h/jour, 11 h de repos)."
                )
            )

        order_rng = random.Random()
        order_rng.shuffle(alternatives)
        week.write(
            {
                "proposal_alternatives": alternatives,
                "proposal_index": 0,
                "customized": True,
            }
        )
        week._apply_proposal_index(0)
        return self._planning_generation_result(week)

    def _planning_generation_result(self, week):
        alternatives = week.proposal_alternatives or []
        proposal = alternatives[week.proposal_index] if alternatives else {}
        return {
            "proposal_count": week.proposal_count,
            "proposal_index": week.proposal_index,
            "proposal_label": proposal.get("label"),
            "uncovered_hours": week.uncovered_hours,
        }

    @api.model
    def cycle_planning_proposal(self, week_start, step=1):
        """Affiche la proposition suivante ou precedente (memorisee en JSON)."""
        self._check_planning_admin_role()
        week = self._ensure_week(self._normalize_week_start(week_start))
        week.action_cycle_proposal(step)
        alternatives = week.proposal_alternatives or []
        proposal = alternatives[week.proposal_index] if alternatives else {}
        return {
            "proposal_count": week.proposal_count,
            "proposal_index": week.proposal_index,
            "proposal_label": proposal.get("label"),
        }

    @api.model
    def validate_planning_week(self, week_start):
        self._check_planning_admin_role()
        week = self._ensure_week(self._normalize_week_start(week_start))
        week.action_validate()
        return True

    @api.model
    def apply_template_to_week(self, week_start):
        self._check_planning_admin_role()
        week = self._ensure_week(self._normalize_week_start(week_start))
        if week._is_past_week():
            raise UserError(_("Impossible d'appliquer le modele sur une semaine passee."))
        week.write({"customized": False})
        week._apply_company_template()
        return True

    @api.model
    def save_week_as_default_template(self, week_start):
        """Enregistre le planning de la semaine comme emploi du temps type."""
        self._check_planning_admin_role()
        week = self._ensure_week(self._normalize_week_start(week_start))
        if not week.shift_ids:
            raise UserError(_("Cette semaine ne contient aucun creneau a enregistrer comme modele."))
        self.env.company.sudo().save_template_from_week_shifts(week)
        return True

    def _shifts_for_week(self, week):
        if not week:
            return self.env["refuge.schedule.shift"]
        shifts = self.env["refuge.schedule.shift"].sudo().search(
            [("week_id", "=", week.id)],
            order="date, start_hour, employee_id",
        )
        return shifts.filtered(lambda shift: shift.employee_id._is_refuge_plannable())

    def _serialize_tables(self, tables, active_order_counts=None):
        active_order_counts = active_order_counts or {}
        base_url = self.env["refuge.table"]._get_public_base_url()
        result = []
        for table in tables:
            app_url = f"{base_url}/refuge/app?table={table.token}"
            qr_code_url = (
                f"{base_url}/report/barcode/?barcode_type=QR"
                f"&value={quote(app_url)}&width=220&height=220"
            )
            result.append(
                {
                    "id": table.id,
                    "name": table.name,
                    "seats": table.seats,
                    "note": table.note or "",
                    "active": table.active,
                    "token": table.token,
                    "public_url": app_url,
                    "qr_code_url": qr_code_url,
                    "active_orders": active_order_counts.get(table.id, 0),
                }
            )
        return result

    def _serialize_week(self, week):
        if not week:
            return False
        alternatives = week.proposal_alternatives or []
        proposal_labels = []
        if isinstance(alternatives, list):
            proposal_labels = [
                {
                    "index": index,
                    "label": item.get("label") or _("Proposition %(num)s") % {"num": index + 1},
                    "is_reference": bool(item.get("is_reference")),
                    "score": item.get("score") or 0.0,
                }
                for index, item in enumerate(alternatives)
            ]
        return {
            "id": week.id,
            "name": week.name,
            "week_start": week.week_start.isoformat() if week.week_start else False,
            "state": week.state,
            "customized": bool(week.customized),
            "warning_text": week.warning_text or "",
            "uncovered_hours": week.uncovered_hours,
            "is_past": week._is_past_week(),
            "proposal_count": week.proposal_count,
            "proposal_index": week.proposal_index,
            "proposal_labels": proposal_labels,
        }

    def _serialize_order(self, order):
        table = order.refuge_table_id
        return {
            "id": order.id,
            "name": order.pos_reference or order.name,
            "source": order.refuge_source or "pos",
            "state": order.refuge_preparation_state or "pending",
            "pos_state": order.state,
            "table_id": table.id if table else False,
            "table_name": table.name if table else "",
            "customer_name": order.refuge_customer_name or (order.partner_id.name if order.partner_id else ""),
            "order_datetime": order.date_order.isoformat() if order.date_order else False,
            "amount_total": order.amount_total,
            "note": order.note or "",
            "lines": [
                {
                    "id": line.id,
                    "product_name": self._product_label(line.product_id),
                    "qty": line.qty,
                    "price_unit": line.price_unit,
                    "subtotal": line.price_subtotal,
                }
                for line in order.lines.sorted("id")
            ],
        }

    def _serialize_employee(self, employee, employee_shift_hours, employee_shift_count):
        availability_map = {}
        for availability in employee.refuge_availability_ids:
            availability_map[availability.weekday] = {
                "id": availability.id,
                "availability": availability.availability,
                "preferred_start": availability.preferred_start,
                "preferred_end": availability._preferred_end_slot_hour(),
                "preferred_ends_next_day": availability.preferred_ends_next_day,
                "note": availability.note or "",
            }
        return {
            "id": employee.id,
            "name": employee.name,
            "first_name": (employee.refuge_first_name or "").strip(),
            "last_name": (employee.refuge_last_name or "").strip(),
            "job_label": employee.job_id.name or "",
            "weekly_hours": employee.refuge_weekly_hours,
            "preferred_hours": employee.refuge_preferred_hours or "",
            "preferred_start": employee.refuge_preferred_start,
            "preferred_end": employee.refuge_preferred_end,
            "preferred_ends_next_day": bool(employee.refuge_preferred_ends_next_day),
            "email": employee.refuge_email or employee.work_email or "",
            "private_phone": employee.private_phone or "",
            "shift_hours": employee_shift_hours.get(employee.id, 0.0),
            "shift_count": employee_shift_count.get(employee.id, 0),
            "availability_map": availability_map,
        }
