from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models


class RefugeAppService(models.AbstractModel):
    _name = "refuge.app.service"
    _description = "Service applicatif OWL Refuge"

    @api.model
    def get_app_payload(self, week_id=False):
        current_week = self._get_active_week(week_id)
        orders = self.env["refuge.service.order"].sudo().search([], order="order_datetime desc, id desc", limit=40)
        tables = self.env["refuge.table"].sudo().search([], order="sequence, name")
        products = self.env["product.template"].sudo().search(
            [("default_code", "!=", "REFUGE_LOYALTY_REWARD")],
            order="refuge_menu_category, name",
            limit=120,
        )
        customers = self.env["res.partner"].sudo().search(
            [("refuge_partner_type", "=", "client")],
            order="refuge_loyalty_points desc, refuge_total_spent desc, name asc",
            limit=40,
        )
        suppliers = self.env["res.partner"].sudo().search(
            [("refuge_partner_type", "=", "supplier")],
            order="name asc",
            limit=30,
        )
        employees = self.env["hr.employee"].sudo().search([], order="name asc")
        weeks = self.env["refuge.schedule.week"].sudo().search([], order="week_start desc", limit=16)
        shifts = current_week.shift_ids.sorted(lambda shift: (shift.date, shift.start_hour, shift.employee_id.name))
        opening_slots = self.env.company.refuge_opening_slot_ids.sorted(key=lambda slot: (int(slot.weekday), slot.start_hour))

        active_order_counts = {
            row["table_id"][0]: row["table_id_count"]
            for row in self.env["refuge.service.order"].sudo().read_group(
                [("state", "in", ["pending", "preparing", "ready"]), ("table_id", "!=", False)],
                ["table_id"],
                ["table_id"],
            )
            if row.get("table_id")
        }

        supplier_product_counts = defaultdict(int)
        for template in self.env["product.template"].sudo().search([("seller_ids", "!=", False)]):
            for seller in template.seller_ids:
                supplier_product_counts[seller.partner_id.id] += 1

        employee_shift_hours = defaultdict(float)
        employee_shift_count = defaultdict(int)
        for shift in shifts:
            employee_shift_hours[shift.employee_id.id] += shift.duration
            employee_shift_count[shift.employee_id.id] += 1

        low_stock_products = products.filtered(
            lambda product: product.refuge_stock_minimum > 0 and product.qty_available <= product.refuge_stock_minimum
        )

        payload = {
            "generated_at": fields.Datetime.now().isoformat(),
            "active_week_id": current_week.id if current_week else False,
            "stats": {
                "pending_orders": len(orders.filtered(lambda order: order.state == "pending")),
                "preparing_orders": len(orders.filtered(lambda order: order.state == "preparing")),
                "ready_orders": len(orders.filtered(lambda order: order.state == "ready")),
                "active_tables": len(tables.filtered("active")),
                "low_stock_products": len(low_stock_products),
                "loyalty_clients": len(customers.filtered(lambda partner: partner.refuge_loyalty_points >= 50)),
                "supplier_count": len(suppliers),
                "employee_count": len(employees),
                "uncovered_hours": current_week.uncovered_hours if current_week else 0.0,
            },
            "weeks": [
                {
                    "id": week.id,
                    "name": week.name,
                    "week_start": week.week_start.isoformat() if week.week_start else False,
                    "state": week.state,
                    "warning_text": week.warning_text or "",
                    "uncovered_hours": week.uncovered_hours,
                }
                for week in weeks
            ],
            "current_week": self._serialize_week(current_week),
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
            "tables": [
                {
                    "id": table.id,
                    "name": table.name,
                    "seats": table.seats,
                    "note": table.note or "",
                    "active": table.active,
                    "public_url": table.public_url,
                    "qr_code_url": table.qr_code_url,
                    "active_orders": active_order_counts.get(table.id, 0),
                }
                for table in tables
            ],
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
                    "points": partner.refuge_loyalty_points,
                    "status": partner.refuge_loyalty_status or "",
                    "total_spent": partner.refuge_total_spent,
                    "last_activity": partner.refuge_loyalty_last_activity.isoformat()
                    if partner.refuge_loyalty_last_activity
                    else False,
                    "notes": partner.comment or "",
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
                    "notes": supplier.comment or "",
                    "product_count": supplier_product_counts.get(supplier.id, 0),
                }
                for supplier in suppliers
            ],
            "employees": [self._serialize_employee(employee, employee_shift_hours, employee_shift_count) for employee in employees],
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
                for shift in shifts
            ],
        }
        return payload

    @api.model
    def set_order_state(self, order_id, target_state):
        order = self.env["refuge.service.order"].sudo().browse(order_id).exists()
        if not order:
            return False
        if target_state == "pending":
            order.write({"state": "pending"})
        elif target_state == "preparing":
            order.action_set_preparing()
        elif target_state == "ready":
            order.action_set_ready()
        elif target_state == "cancelled":
            order.action_cancel()
        return True

    def _get_active_week(self, week_id=False):
        week_model = self.env["refuge.schedule.week"].sudo()
        if week_id:
            week = week_model.browse(int(week_id)).exists()
            if week:
                return week
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday())
        week = week_model.search([("week_start", "=", monday)], limit=1)
        return week or week_model.search([], order="week_start desc", limit=1)

    def _serialize_week(self, week):
        if not week:
            return False
        return {
            "id": week.id,
            "name": week.name,
            "week_start": week.week_start.isoformat() if week.week_start else False,
            "state": week.state,
            "warning_text": week.warning_text or "",
            "uncovered_hours": week.uncovered_hours,
        }

    def _serialize_order(self, order):
        return {
            "id": order.id,
            "name": order.name,
            "source": order.source,
            "state": order.state,
            "table_id": order.table_id.id if order.table_id else False,
            "table_name": order.table_id.name if order.table_id else "",
            "customer_name": order.customer_name or "",
            "order_datetime": order.order_datetime.isoformat() if order.order_datetime else False,
            "amount_total": order.amount_total,
            "note": order.note or "",
            "lines": [
                {
                    "id": line.id,
                    "product_name": line.product_id.display_name,
                    "qty": line.qty,
                    "price_unit": line.price_unit,
                    "subtotal": line.subtotal,
                }
                for line in order.line_ids.sorted("id")
            ],
        }

    def _serialize_employee(self, employee, employee_shift_hours, employee_shift_count):
        availability_map = {}
        for availability in employee.refuge_availability_ids:
            availability_map[availability.weekday] = {
                "id": availability.id,
                "availability": availability.availability,
                "preferred_start": availability.preferred_start,
                "preferred_end": availability.preferred_end,
                "note": availability.note or "",
            }
        return {
            "id": employee.id,
            "name": employee.name,
            "job_label": employee.job_id.name or "",
            "weekly_hours": employee.refuge_weekly_hours,
            "preferred_hours": employee.refuge_preferred_hours or "",
            "email": employee.refuge_email or employee.work_email or "",
            "shift_hours": employee_shift_hours.get(employee.id, 0.0),
            "shift_count": employee_shift_count.get(employee.id, 0),
            "availability_map": availability_map,
        }
