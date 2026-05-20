import json
import logging
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

REFUGE_PREPARATION_STATES = [
    ("pending", "En attente"),
    ("preparing", "En preparation"),
    ("ready", "Prete"),
    ("done", "Terminee"),
    ("cancelled", "Annulee"),
]


class PosOrder(models.Model):
    _inherit = "pos.order"

    refuge_loyalty_reward_code = fields.Char("Code recompense fidelite")
    refuge_loyalty_rewards_json = fields.Text("Detail recompenses fidelite")
    refuge_loyalty_free_product_id = fields.Many2one(
        "product.product",
        string="Boisson offerte",
        ondelete="set null",
    )
    refuge_loyalty_points_spent = fields.Integer("Points depenses")
    refuge_loyalty_points_deducted = fields.Boolean(
        "Points fidelite deja debites",
        default=False,
        help="Les points sont debites a la creation de la commande table ; evite une double utilisation.",
    )
    refuge_loyalty_points_earned = fields.Integer("Points gagnes", readonly=True)
    refuge_loyalty_balance_after = fields.Integer("Solde fidelite apres vente", readonly=True)
    refuge_preparation_state = fields.Selection(
        REFUGE_PREPARATION_STATES,
        string="Preparation",
        default="pending",
        index=True,
    )
    refuge_source = fields.Selection(
        [("table", "Table"), ("pos", "POS")],
        string="Origine",
        default="pos",
        index=True,
    )
    refuge_table_id = fields.Many2one("refuge.table", string="Table Refuge", ondelete="set null")
    refuge_customer_name = fields.Char("Nom client table")

    @api.model
    def _order_fields(self, ui_order):
        values = super()._order_fields(ui_order)
        values.update(
            {
                "refuge_loyalty_reward_code": ui_order.get("refuge_loyalty_reward_code"),
                "refuge_loyalty_points_spent": ui_order.get("refuge_loyalty_points_spent", 0),
                "refuge_source": "pos",
            }
        )
        if not values.get("refuge_preparation_state"):
            values["refuge_preparation_state"] = "pending"
        return values

    @api.model
    def _refuge_build_pos_reference(self, session, sequence_number, login_number=None):
        login_number = login_number if login_number is not None else session.login_number
        uid = f"{session.id:05d}-{login_number:03d}-{sequence_number:04d}"
        return f"Order {uid}", uid

    def _refuge_ensure_pos_reference(self):
        for order in self:
            reference = order.pos_reference
            if reference and isinstance(reference, str):
                continue
            session = order.session_id
            if not session:
                continue
            sequence_number = order.sequence_number or session.sequence_number
            pos_reference, _uid = self._refuge_build_pos_reference(session, sequence_number)
            order.write(
                {
                    "pos_reference": pos_reference,
                    "sequence_number": sequence_number,
                }
            )
            if session.sequence_number <= sequence_number:
                session.sudo().write({"sequence_number": sequence_number + 1})

    @api.model
    def _export_for_ui(self, order):
        order._refuge_ensure_pos_reference()
        data = super()._export_for_ui(order)
        data.update(
            {
                "refuge_loyalty_reward_code": order.refuge_loyalty_reward_code,
                "refuge_loyalty_points_spent": order.refuge_loyalty_points_spent or 0,
                "refuge_loyalty_points_deducted": order.refuge_loyalty_points_deducted,
                "refuge_loyalty_reward_amount": 0,
            }
        )
        return data

    @api.model
    def _refuge_kitchen_domain(self):
        return [
            ("state", "!=", "cancel"),
            ("refuge_preparation_state", "in", ["pending", "preparing", "ready"]),
        ]

    @api.model
    def _refuge_new_reward_identifier_code(self):
        return str(uuid.uuid4())

    @api.model
    def _refuge_loyalty_reward_map(self):
        program = self.env.company._get_refuge_loyalty_program()
        if not program:
            return {}
        rewards = program.reward_ids
        return {
            "discount_5": rewards.filtered(
                lambda r: r.reward_type == "discount" and int(r.required_points or 0) == 50
            )[:1],
            "discount_10": rewards.filtered(
                lambda r: r.reward_type == "discount" and int(r.required_points or 0) == 100
            )[:1],
            "free_drink": rewards.filtered(
                lambda r: r.reward_type == "product" and int(r.required_points or 0) >= 200
            )[:1],
        }

    def _refuge_loyalty_reward_line_meta(self, reward, card, points_cost):
        return {
            "is_reward_line": True,
            "reward_id": reward.id,
            "coupon_id": card.id,
            "reward_identifier_code": self._refuge_new_reward_identifier_code(),
            "points_cost": float(points_cost),
        }

    @api.model
    def _refuge_get_or_create_pos_session(self):
        PosSession = self.env["pos.session"].sudo()
        session = PosSession.search(
            [("state", "in", ["opening_control", "opened"])],
            order="id desc",
            limit=1,
        )
        if session:
            return session
        config = self.env["pos.config"].sudo().search([("name", "=", "Refuge des Aventuriers")], limit=1)
        if not config:
            config = self.env["pos.config"].sudo().search([], limit=1)
        if not config:
            return False
        try:
            opener = self.env.ref("base.user_admin").sudo()
            session = PosSession.create({"config_id": config.id, "user_id": opener.id})
            session.action_pos_session_open()
            return session
        except Exception:
            return False

    @api.model
    def refuge_create_table_order(
        self,
        table,
        line_specs,
        partner=False,
        customer_name=False,
        note=False,
        loyalty_reward_code=False,
        loyalty_free_product_id=False,
        loyalty_selections=False,
    ):
        """Cree une commande POS brouillon depuis l'app table (QR)."""
        self = self.sudo()
        table = table.sudo()
        session = self._refuge_get_or_create_pos_session()
        if not session:
            raise UserError(_("Impossible d'ouvrir une session POS pour enregistrer la commande."))

        product_ids = [line["product_id"] for line in line_specs]
        products = self.env["product.product"].sudo().browse(product_ids)
        mapped = {product.id: product for product in products}
        line_commands = []
        amount_total = 0.0
        for spec in line_specs:
            product = mapped.get(spec["product_id"])
            if not product:
                continue
            qty = spec["qty"]
            price_unit = product.lst_price
            subtotal = price_unit * qty
            amount_total += subtotal
            line_commands.append(
                (
                    0,
                    0,
                    {
                        "product_id": product.id,
                        "name": product.display_name,
                        "qty": qty,
                        "price_unit": price_unit,
                        "price_subtotal": subtotal,
                        "price_subtotal_incl": subtotal,
                    },
                )
            )
        if not line_commands:
            raise UserError(_("Aucun produit valide dans la commande."))

        loyalty_points_spent = 0
        loyalty_reward_code_value = False
        loyalty_rewards_json = False
        loyalty_free_product = False
        if partner and (loyalty_selections or loyalty_reward_code):
            partner = partner.sudo()
            if loyalty_selections:
                resolved = partner.refuge_loyalty_resolve_selections(loyalty_selections, line_specs)
            else:
                resolved = partner.refuge_loyalty_resolve_selections(
                    {
                        "discount_code": loyalty_reward_code if loyalty_reward_code != "free_drink" else False,
                        "free_units": (
                            [{"product_id": loyalty_free_product_id, "units": 1}]
                            if loyalty_reward_code == "free_drink" and loyalty_free_product_id
                            else []
                        ),
                    },
                    line_specs,
                )
            loyalty_points_spent = resolved["points_spent"]
            loyalty_rewards_json = resolved["reward_codes_json"]
            codes = [r["code"] for r in resolved["rewards"]]
            loyalty_reward_code_value = ",".join(dict.fromkeys(codes))

            reward_map = self._refuge_loyalty_reward_map()
            free_reward = reward_map.get("free_drink")
            loyalty_card = partner._refuge_ensure_loyalty_card()
            if not loyalty_card:
                raise UserError(_("Carte de fidelite introuvable pour ce client."))

            for app in resolved["free_product_applications"]:
                product = self.env["product.product"].sudo().browse(app["product_id"])
                free_points_cost = (
                    free_reward.required_points if free_reward else 200
                )
                reward_meta = (
                    self._refuge_loyalty_reward_line_meta(
                        free_reward, loyalty_card, free_points_cost
                    )
                    if free_reward
                    else {}
                )
                for _index in range(int(app["units"])):
                    amount_total, line_commands = self._refuge_apply_free_product_line(
                        product, line_commands, amount_total, reward_meta=reward_meta
                    )
                if not loyalty_free_product:
                    loyalty_free_product = product

            if resolved["discount_amount"]:
                discount_code = resolved["discount_code"]
                discount_reward = reward_map.get(discount_code)
                if not discount_reward or not discount_reward.discount_line_product_id:
                    raise UserError(_("Recompense de remise fidelite introuvable dans le programme Odoo."))
                discount_product = discount_reward.discount_line_product_id
                line_commands.append(
                    (
                        0,
                        0,
                        {
                            **self._refuge_loyalty_reward_line_meta(
                                discount_reward, loyalty_card, discount_reward.required_points
                            ),
                            "product_id": discount_product.id,
                            "name": discount_reward.description or discount_product.display_name,
                            "qty": 1,
                            "price_unit": -resolved["discount_amount"],
                            "price_subtotal": -resolved["discount_amount"],
                            "price_subtotal_incl": -resolved["discount_amount"],
                        },
                    )
                )
                amount_total = max(amount_total - resolved["discount_amount"], 0.0)

        sequence_number = session.sequence_number
        pos_reference, _uid = self._refuge_build_pos_reference(session, sequence_number)
        order = self.create(
            {
                "name": pos_reference,
                "pos_reference": pos_reference,
                "sequence_number": sequence_number,
                "session_id": session.id,
                "company_id": session.company_id.id,
                "partner_id": partner.id if partner else False,
                "amount_total": amount_total,
                "amount_tax": 0.0,
                "amount_paid": 0.0,
                "amount_return": 0.0,
                "state": "draft",
                "refuge_source": "table",
                "refuge_preparation_state": "pending",
                "refuge_loyalty_reward_code": loyalty_reward_code_value,
                "refuge_loyalty_rewards_json": loyalty_rewards_json,
                "refuge_loyalty_free_product_id": loyalty_free_product.id if loyalty_free_product else False,
                "refuge_loyalty_points_spent": loyalty_points_spent,
                "refuge_table_id": table.id,
                "refuge_customer_name": customer_name or False,
                "note": note or False,
                "table_id": table.restaurant_table_id.id if table.restaurant_table_id else False,
                "lines": line_commands,
            }
        )
        session.sudo().write({"sequence_number": sequence_number + 1})

        if partner and loyalty_points_spent > 0:
            partner.refuge_deduct_loyalty_points(loyalty_points_spent)
            order.refuge_loyalty_points_deducted = True

        return order

    def _refuge_loyalty_reserved_points(self, partner):
        """Points deja debites sur commandes table brouillon (en attente de paiement POS)."""
        if not partner:
            return 0
        if self:
            orders = self.filtered(
                lambda o: o.refuge_loyalty_points_deducted and o.refuge_loyalty_points_spent
            )
        else:
            orders = self.env["pos.order"].sudo().search(
                [
                    ("partner_id", "=", partner.id),
                    ("state", "=", "draft"),
                    ("refuge_loyalty_points_deducted", "=", True),
                    ("refuge_loyalty_points_spent", ">", 0),
                ]
            )
        return sum(orders.mapped("refuge_loyalty_points_spent"))

    def validate_coupon_programs(self, point_changes, new_codes):
        """
        Autorise le paiement POS si les points ont deja ete debites (commande table).

        Odoo appelle cette methode avec un recordset vide ([]), donc la compensation
        doit aussi passer par les commandes brouillon du partenaire.
        """
        from odoo.tools import float_compare

        point_changes = {int(k): v for k, v in (point_changes or {}).items()}
        Card = self.env["loyalty.card"].sudo()
        for coupon_id, change in list(point_changes.items()):
            if change >= 0:
                continue
            card = Card.browse(coupon_id).exists()
            if not card or not card.partner_id:
                continue
            needed = -change
            if float_compare(card.points, needed, 2) != -1:
                continue
            reserved = self._refuge_loyalty_reserved_points(card.partner_id)
            if reserved:
                point_changes[coupon_id] = change + min(reserved, needed)
        return super().validate_coupon_programs(point_changes, new_codes)

    def confirm_coupon_programs(self, coupon_data):
        """Evite un double decompte si les points ont deja ete debites (commande table)."""
        coupon_data = coupon_data or {}
        coupon_data = {int(k): dict(v) for k, v in coupon_data.items()}
        for order in self:
            if not order.refuge_loyalty_points_deducted or not order.refuge_loyalty_points_spent:
                continue
            card = order.partner_id._refuge_get_loyalty_card() if order.partner_id else False
            if not card:
                continue
            entry = coupon_data.setdefault(
                card.id,
                {"points": 0, "program_id": card.program_id.id},
            )
            entry["points"] = entry.get("points", 0) + order.refuge_loyalty_points_spent
        result = super().confirm_coupon_programs(coupon_data)
        for order in self:
            partner = order.partner_id
            if not partner or order.refuge_loyalty_points_deducted:
                continue
            card = partner._refuge_get_loyalty_card()
            if card:
                partner.sudo().write({"refuge_loyalty_points": int(card.points)})
        return result

    @api.model
    def _refuge_apply_free_product_line(self, product, line_commands, amount_total, reward_meta=None):
        """Rend gratuit un produit du panier ou l'ajoute a 0 EUR (ligne recompense POS)."""
        product = product.sudo()
        reward_meta = dict(reward_meta or {})
        free_label = _("Offert fidelite : %s") % product.display_name
        for _cmd, _x2, vals in line_commands:
            if vals.get("product_id") == product.id and vals.get("qty", 0) >= 1:
                unit_price = vals["price_unit"]
                qty = vals["qty"]
                if qty == 1:
                    vals["price_unit"] = 0.0
                    vals["price_subtotal"] = 0.0
                    vals["price_subtotal_incl"] = 0.0
                    vals["name"] = free_label
                    vals.update(reward_meta)
                else:
                    vals["qty"] = qty - 1
                    vals["price_subtotal"] = unit_price * (qty - 1)
                    vals["price_subtotal_incl"] = vals["price_subtotal"]
                    line_commands.append(
                        (
                            0,
                            0,
                            {
                                "product_id": product.id,
                                "name": free_label,
                                "qty": 1,
                                "price_unit": 0.0,
                                "price_subtotal": 0.0,
                                "price_subtotal_incl": 0.0,
                                **reward_meta,
                            },
                        )
                    )
                return max(amount_total - unit_price, 0.0), line_commands
        line_commands.append(
            (
                0,
                0,
                {
                    "product_id": product.id,
                    "name": free_label,
                    "qty": 1,
                    "price_unit": 0.0,
                    "price_subtotal": 0.0,
                    "price_subtotal_incl": 0.0,
                    **reward_meta,
                },
            )
        )
        return amount_total, line_commands

    def action_pos_order_cancel(self):
        for order in self.filtered(
            lambda o: o.refuge_loyalty_points_deducted and o.refuge_loyalty_points_spent and o.partner_id
        ):
            order.partner_id.refuge_refund_loyalty_points(order.refuge_loyalty_points_spent)
        res = super().action_pos_order_cancel()
        self.filtered("refuge_loyalty_points_deducted").write({"refuge_loyalty_points_deducted": False})
        return res

    def refuge_set_preparation_state(self, target_state):
        allowed = {item[0] for item in REFUGE_PREPARATION_STATES}
        if target_state not in allowed:
            raise UserError(_("Etat de preparation invalide."))
        for order in self:
            if target_state == "cancelled":
                if order.state == "draft":
                    order.action_pos_order_cancel()
                order.write({"refuge_preparation_state": "cancelled"})
            else:
                order.write({"refuge_preparation_state": target_state})

    def action_refuge_prep_pending(self):
        self.refuge_set_preparation_state("pending")

    def action_refuge_prep_preparing(self):
        self.refuge_set_preparation_state("preparing")

    def action_refuge_prep_ready(self):
        self.refuge_set_preparation_state("ready")

    def _generate_pos_order_invoice(self):
        """Facture sans PDF : wkhtmltopdf est souvent indisponible en dev Docker."""
        try:
            return super(PosOrder, self.with_context(generate_pdf=False))._generate_pos_order_invoice()
        except Exception as error:
            _logger.warning(
                "Refuge POS : facture creee sans document PDF (%s: %s)",
                type(error).__name__,
                error,
            )
            orders_with_move = self.filtered("account_move")
            if orders_with_move:
                return {
                    "name": "Customer Invoice",
                    "view_mode": "form",
                    "view_id": self.env.ref("account.view_move_form").id,
                    "res_model": "account.move",
                    "type": "ir.actions.act_window",
                    "target": "current",
                    "res_id": orders_with_move.account_move[:1].id,
                }
            raise

    def _process_saved_order(self, draft):
        result = super()._process_saved_order(draft)
        if not draft:
            self._refuge_sync_after_payment()
        return result

    def _refuge_sync_after_payment(self):
        stock_quant = self.env["stock.quant"]
        for order in self:
            if order.refuge_preparation_state == "cancelled":
                continue
            order.refuge_preparation_state = "done"
            if not order.refuge_source:
                order.refuge_source = "pos"

            if order.partner_id:
                earned_points = int(max(order.amount_total, 0))
                partner = order.partner_id
                if order.refuge_loyalty_points_deducted:
                    # Commande table : les points gagnes ne sont pas recopies depuis la carte dans
                    # confirm_coupon_programs ; seul ce hook met a jour le solde partenaire.
                    partner.refuge_apply_loyalty_change(
                        earned_points=earned_points,
                        spent_points=0,
                        amount_total=order.amount_total,
                    )
                else:
                    # POS standard : pos_loyalty a deja credite la carte dans confirm_coupon_programs
                    # et notre override y a synchronise refuge_loyalty_points — ne pas re-ajouter earned.
                    partner.write(
                        {
                            "refuge_total_spent": partner.refuge_total_spent + order.amount_total,
                            "refuge_loyalty_last_activity": fields.Date.today(),
                        }
                    )
                    partner._refuge_ensure_loyalty_card(points=partner.refuge_loyalty_points)
                order.write(
                    {
                        "refuge_loyalty_points_earned": earned_points,
                        "refuge_loyalty_balance_after": partner.refuge_loyalty_points,
                    }
                )

            stock_location = order.session_id.config_id.picking_type_id.default_location_src_id
            for line in order.lines.filtered(lambda l: l.product_id.type == "product" and l.price_subtotal >= 0):
                bom = self.env["mrp.bom"]._bom_find(line.product_id, bom_type="phantom")[line.product_id]
                if not bom:
                    continue
                _boms, components = bom.explode(line.product_id, line.qty)
                for component_line, data in components:
                    stock_quant._update_available_quantity(
                        component_line.product_id,
                        stock_location,
                        quantity=-data["qty"],
                    )
