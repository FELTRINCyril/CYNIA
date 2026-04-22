/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

class RefugeBarmanDashboard extends Component {
    static template = "refuge_aventuriers.RefugeBarmanDashboard";

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            orders: [],
            linesByOrder: {},
        });
        onWillStart(() => this.loadOrders());
        this._poll = setInterval(() => this.loadOrders(true), 5000);
        onWillUnmount(() => clearInterval(this._poll));
    }

    async loadOrders(silent = false) {
        if (!silent) {
            this.state.loading = true;
        }
        const orders = await this.orm.searchRead(
            "refuge.service.order",
            [["state", "!=", "cancelled"]],
            ["name", "source", "table_id", "customer_name", "order_datetime", "amount_total", "state", "line_ids"]
        );
        const lineIds = orders.flatMap((order) => order.line_ids);
        const lines = lineIds.length
            ? await this.orm.searchRead(
                  "refuge.service.order.line",
                  [["id", "in", lineIds]],
                  ["order_id", "product_id", "qty", "subtotal"]
              )
            : [];
        const linesByOrder = {};
        for (const line of lines) {
            const orderId = line.order_id[0];
            linesByOrder[orderId] ||= [];
            linesByOrder[orderId].push(line);
        }
        this.state.orders = orders;
        this.state.linesByOrder = linesByOrder;
        this.state.loading = false;
    }

    async setState(order, methodName) {
        await this.orm.call("refuge.service.order", methodName, [[order.id]]);
        await this.loadOrders(true);
        this.notification.add(_t("Commande mise a jour."), { type: "success" });
    }
}

class RefugeScheduleDashboard extends Component {
    static template = "refuge_aventuriers.RefugeScheduleDashboard";

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            weeks: [],
            activeWeekId: null,
            activeWeek: null,
            employees: [],
            shifts: [],
            availabilities: [],
        });
        onWillStart(() => this.loadData());
    }

    async loadData() {
        this.state.loading = true;
        this.state.weeks = await this.orm.searchRead(
            "refuge.schedule.week",
            [],
            ["name", "week_start", "state", "warning_text", "uncovered_hours"],
            { order: "week_start desc", limit: 20 }
        );
        if (!this.state.weeks.length) {
            const monday = this.getMondayString();
            await this.orm.create("refuge.schedule.week", [{ week_start: monday }]);
            this.state.weeks = await this.orm.searchRead(
                "refuge.schedule.week",
                [],
                ["name", "week_start", "state", "warning_text", "uncovered_hours"],
                { order: "week_start desc", limit: 20 }
            );
        }
        this.state.activeWeekId ||= this.state.weeks[0]?.id;
        await this.loadWeekContext();
        this.state.loading = false;
    }

    async loadWeekContext() {
        this.state.activeWeek = this.state.weeks.find((week) => week.id === this.state.activeWeekId) || null;
        this.state.employees = await this.orm.searchRead(
            "hr.employee",
            [],
            ["name", "job_id", "refuge_weekly_hours"],
            { order: "name asc" }
        );
        this.state.availabilities = await this.orm.searchRead(
            "refuge.employee.availability",
            [],
            ["employee_id", "weekday", "availability", "preferred_start", "preferred_end", "note"],
            { order: "employee_id, weekday" }
        );
        this.state.shifts = this.state.activeWeekId
            ? await this.orm.searchRead(
                  "refuge.schedule.shift",
                  [["week_id", "=", this.state.activeWeekId]],
                  ["date", "employee_id", "role", "start_hour", "end_hour", "duration", "state"],
                  { order: "date asc, start_hour asc" }
              )
            : [];
    }

    getMondayString() {
        const today = new Date();
        const diff = today.getDate() - ((today.getDay() + 6) % 7);
        const monday = new Date(today.setDate(diff));
        return monday.toISOString().slice(0, 10);
    }

    weekdayLabel(day) {
        return {
            0: "Lun",
            1: "Mar",
            2: "Mer",
            3: "Jeu",
            4: "Ven",
            5: "Sam",
            6: "Dim",
        }[Number(day)];
    }

    getAvailability(employeeId, weekday) {
        return (
            this.state.availabilities.find(
                (availability) =>
                    availability.employee_id[0] === employeeId && Number(availability.weekday) === Number(weekday)
            ) || null
        );
    }

    async changeAvailability(employeeId, weekday, event) {
        const record = this.getAvailability(employeeId, weekday);
        const values = { employee_id: employeeId, weekday: String(weekday), availability: event.target.value };
        if (record) {
            await this.orm.write("refuge.employee.availability", [record.id], values);
        } else {
            await this.orm.create("refuge.employee.availability", [values]);
        }
        await this.loadWeekContext();
    }

    async selectWeek(event) {
        this.state.activeWeekId = Number(event.target.value);
        await this.loadWeekContext();
    }

    async createWeek() {
        const monday = this.getMondayString();
        this.state.activeWeekId = await this.orm.create("refuge.schedule.week", [{ week_start: monday }]);
        await this.loadData();
    }

    async generateWeek() {
        await this.orm.call("refuge.schedule.week", "action_generate_proposal", [[this.state.activeWeekId]]);
        await this.loadData();
        this.notification.add(_t("Planning genere."), { type: "success" });
    }

    async validateWeek() {
        await this.orm.call("refuge.schedule.week", "action_validate", [[this.state.activeWeekId]]);
        await this.loadData();
    }

    async addShift() {
        if (!this.state.employees.length || !this.state.activeWeek) {
            return;
        }
        await this.orm.create("refuge.schedule.shift", [
            {
                week_id: this.state.activeWeekId,
                employee_id: this.state.employees[0].id,
                date: this.state.activeWeek.week_start,
                role: (this.state.employees[0].job_id && this.state.employees[0].job_id[1]) || "Equipe",
                start_hour: 10,
                end_hour: 17.5,
            },
        ]);
        await this.loadWeekContext();
    }

    async updateShift(shiftId, fieldName, event) {
        const value = ["start_hour", "end_hour"].includes(fieldName)
            ? Number(event.target.value)
            : fieldName === "employee_id"
              ? Number(event.target.value)
            : event.target.value;
        await this.orm.write("refuge.schedule.shift", [shiftId], { [fieldName]: value });
        await this.loadWeekContext();
    }

    async deleteShift(shiftId) {
        await this.orm.unlink("refuge.schedule.shift", [shiftId]);
        await this.loadWeekContext();
    }
}

registry.category("actions").add("refuge_barman_dashboard", RefugeBarmanDashboard);
registry.category("actions").add("refuge_schedule_dashboard", RefugeScheduleDashboard);
