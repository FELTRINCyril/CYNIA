/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

function pad(value) {
    return String(value).padStart(2, "0");
}

function formatLocalDate(dateObj) {
    return `${dateObj.getFullYear()}-${pad(dateObj.getMonth() + 1)}-${pad(dateObj.getDate())}`;
}

function parseLocalDate(dateText) {
    if (!dateText) {
        return new Date();
    }
    const [year, month, day] = dateText.split("-").map(Number);
    return new Date(year, (month || 1) - 1, day || 1);
}

class RefugeBarmanDashboard extends Component {
    static template = "refuge_aventuriers.RefugeBarmanDashboard";

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            orders: [],
            linesByOrder: {},
            errorMessage: null,
        });
        onWillStart(() => this.loadOrders());
        this._poll = setInterval(() => this.loadOrders(true), 5000);
        onWillUnmount(() => clearInterval(this._poll));
    }

    async loadOrders(silent = false) {
        if (!silent) {
            this.state.loading = true;
        }
        this.state.errorMessage = null;
        try {
            const orders = await this.orm.searchRead(
                "pos.order",
                [
                    ["state", "!=", "cancel"],
                    ["refuge_preparation_state", "in", ["pending", "preparing", "ready"]],
                ],
                [
                    "name",
                    "pos_reference",
                    "refuge_source",
                    "refuge_table_id",
                    "refuge_customer_name",
                    "date_order",
                    "amount_total",
                    "refuge_preparation_state",
                    "lines",
                ]
            );
            const lineIds = orders.flatMap((order) => order.lines);
            const lines = lineIds.length
                ? await this.orm.searchRead(
                      "pos.order.line",
                      [["id", "in", lineIds]],
                      ["order_id", "product_id", "qty", "price_subtotal"]
                  )
                : [];
            const linesByOrder = {};
            for (const line of lines) {
                const orderId = line.order_id[0];
                linesByOrder[orderId] ||= [];
                linesByOrder[orderId].push({
                    ...line,
                    subtotal: line.price_subtotal,
                });
            }
            this.state.orders = orders.map((order) => ({
                ...order,
                name: order.pos_reference || order.name,
                source: order.refuge_source,
                customer_name: order.refuge_customer_name,
                order_datetime: order.date_order,
                state: order.refuge_preparation_state,
                table_id: order.refuge_table_id,
            }));
            this.state.linesByOrder = linesByOrder;
        } catch (_error) {
            this.state.errorMessage =
                "Impossible de recuperer les commandes. Verifiez la connexion puis reessayez.";
        }
        this.state.loading = false;
    }

    async setState(order, methodName) {
        const methodMap = {
            action_set_preparing: "action_refuge_prep_preparing",
            action_set_ready: "action_refuge_prep_ready",
        };
        const posMethod = methodMap[methodName];
        if (!posMethod) {
            return;
        }
        await this.orm.call("pos.order", posMethod, [[order.id]]);
        await this.loadOrders(true);
        this.notification.add(_t("Commande mise a jour."), { type: "success" });
    }

    formatDateTime(value) {
        if (!value) {
            return "";
        }
        return new Intl.DateTimeFormat("fr-FR", {
            dateStyle: "short",
            timeStyle: "short",
        }).format(new Date(value));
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
            openingSlots: [],
            panelPage: "availability",
            isDragging: false,
            modal: {
                open: false,
                saving: false,
                confirmDelete: false,
                entryId: null,
                draft: {
                    employee_id: "",
                    role: "",
                    date: "",
                    start_hour: 10,
                    end_hour: 11,
                    state: "proposed",
                },
            },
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
        this.state.openingSlots = await this.orm.searchRead(
            "refuge.company.opening.slot",
            [],
            ["weekday", "label", "start_hour", "end_hour"],
            { order: "weekday asc, start_hour asc" }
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

    get weekDays() {
        if (!this.state.activeWeek?.week_start) {
            return [];
        }
        const monday = parseLocalDate(this.state.activeWeek.week_start);
        return [0, 1, 2, 3, 4, 5, 6].map((offset) => {
            const current = new Date(monday);
            current.setDate(monday.getDate() + offset);
            return {
                weekday: (offset + 1) % 7,
                date: formatLocalDate(current),
                label: new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "2-digit", month: "2-digit" }).format(
                    current
                ),
            };
        });
    }

    slotsForWeekday(weekday) {
        return (this.state.openingSlots || []).filter((slot) => Number(slot.weekday) === Number(weekday));
    }

    shiftsForDay(date) {
        return (this.state.shifts || []).filter((shift) => shift.date === date);
    }

    dayEventsWithLane(date) {
        const events = this.shiftsForDay(date)
            .slice()
            .sort((a, b) => (a.start_hour - b.start_hour) || (a.end_hour - b.end_hour) || (a.id - b.id));
        const laneEnd = [];
        const withLane = [];
        for (const event of events) {
            let lane = laneEnd.findIndex((endHour) => endHour <= event.start_hour);
            if (lane === -1) {
                lane = laneEnd.length;
                laneEnd.push(event.end_hour);
            } else {
                laneEnd[lane] = event.end_hour;
            }
            withLane.push({ ...event, _lane: lane, _laneCount: Math.max(laneEnd.length, 1) });
        }
        return withLane;
    }

    calendarHours() {
        const hours = [];
        for (let hour = 10; hour <= 25; hour += 1) {
            hours.push(hour);
        }
        return hours;
    }

    shiftStyle(shift) {
        const pxPerHour = 44;
        const top = (shift.start_hour - 10) * pxPerHour;
        const height = Math.max((shift.end_hour - shift.start_hour) * pxPerHour, 22);
        const laneCount = shift._laneCount || 1;
        const lane = shift._lane || 0;
        const colWidth = 100 / laneCount;
        const leftPercent = lane * colWidth;
        return `top:${top}px;height:${height}px;left:calc(${leftPercent}% + 4px);width:calc(${colWidth}% - 8px);`;
    }

    shiftColorClass(shift) {
        const colors = [
            "rfg-calendar__event--blue",
            "rfg-calendar__event--green",
            "rfg-calendar__event--orange",
            "rfg-calendar__event--purple",
            "rfg-calendar__event--teal",
        ];
        const idx = ((shift.employee_id && shift.employee_id[0]) || shift.id || 0) % colors.length;
        return colors[idx];
    }

    openingStyle(slot) {
        const pxPerHour = 44;
        const top = (slot.start_hour - 10) * pxPerHour;
        const height = Math.max((slot.end_hour - slot.start_hour) * pxPerHour, 12);
        return `top:${top}px;height:${height}px;`;
    }

    isSlotCoveredByBarman(date, slot) {
        return this.shiftsForDay(date).some(
            (shift) =>
                shift.start_hour <= slot.start_hour &&
                shift.end_hour >= slot.end_hour &&
                (shift.role || "").toLowerCase().includes("barman")
        );
    }

    uncoveredSlotsForDay(day) {
        return this.slotsForWeekday(day.weekday).filter((slot) => !this.isSlotCoveredByBarman(day.date, slot));
    }

    onCalendarSlotClick(ev, day) {
        if (!this.state.employees.length || this.state.isDragging) {
            return;
        }
        const container = ev.currentTarget.getBoundingClientRect();
        const relativeY = Math.max(0, Math.min(ev.clientY - container.top, container.height));
        const totalMinutes = ((relativeY / container.height) * (25 - 10) * 60);
        const rounded = Math.round(totalMinutes / 30) * 30;
        const startHour = 10 + (rounded / 60);
        const endHour = Math.min(startHour + 1, 25);
        const preferredBarman = this.state.employees.find((employee) =>
            ((employee.job_id && employee.job_id[1]) || "").toLowerCase().includes("barman")
        );
        const targetEmployee = preferredBarman || this.state.employees[0];
        this.openModal(null, {
            employee_id: String(targetEmployee.id),
            role: (targetEmployee.job_id && targetEmployee.job_id[1]) || "Equipe",
            date: day.date,
            start_hour: startHour,
            end_hour: endHour,
            state: "proposed",
        });
    }

    onEntryDragStart(ev, shift) {
        this.state.isDragging = true;
        ev.dataTransfer.setData("text/plain", String(shift.id));
        ev.dataTransfer.effectAllowed = "move";
    }

    onColumnDragOver(ev) {
        ev.preventDefault();
        ev.dataTransfer.dropEffect = "move";
    }

    async onColumnDrop(ev, day) {
        ev.preventDefault();
        const shiftId = Number(ev.dataTransfer.getData("text/plain"));
        const shift = this.state.shifts.find((entry) => entry.id === shiftId);
        if (!shift) {
            this.state.isDragging = false;
            return;
        }
        const duration = Math.max(shift.end_hour - shift.start_hour, 0.5);
        const container = ev.currentTarget.getBoundingClientRect();
        const relativeY = Math.max(0, Math.min(ev.clientY - container.top, container.height));
        const totalMinutes = ((relativeY / container.height) * (25 - 10) * 60);
        const rounded = Math.round(totalMinutes / 30) * 30;
        let startHour = 10 + (rounded / 60);
        startHour = Math.max(10, Math.min(startHour, 25 - duration));
        const endHour = startHour + duration;
        await this.orm.write("refuge.schedule.shift", [shift.id], {
            date: day.date,
            start_hour: startHour,
            end_hour: endHour,
        });
        await this.loadWeekContext();
        setTimeout(() => {
            this.state.isDragging = false;
        }, 0);
    }

    formatHour(value) {
        const hour = Math.floor(value) % 24;
        const minutes = Math.round((value % 1) * 60);
        return `${String(hour).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;
    }

    getMondayString() {
        const today = new Date();
        const diff = today.getDate() - ((today.getDay() + 6) % 7);
        const monday = new Date(today);
        monday.setDate(diff);
        return formatLocalDate(monday);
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

    async jumpWeek(delta) {
        const anchor = this.state.activeWeek?.week_start || this.getMondayString();
        const monday = parseLocalDate(anchor);
        monday.setDate(monday.getDate() + (delta * 7));
        const target = formatLocalDate(monday);
        let targetWeek = this.state.weeks.find((week) => week.week_start === target);
        if (!targetWeek) {
            const createdId = await this.orm.create("refuge.schedule.week", [{ week_start: target }]);
            await this.loadData();
            targetWeek = this.state.weeks.find((week) => week.id === createdId);
        }
        if (targetWeek) {
            this.state.activeWeekId = targetWeek.id;
            await this.loadWeekContext();
        }
    }

    async goToCurrentWeek() {
        const target = this.getMondayString();
        let targetWeek = this.state.weeks.find((week) => week.week_start === target);
        if (!targetWeek) {
            const createdId = await this.orm.create("refuge.schedule.week", [{ week_start: target }]);
            await this.loadData();
            targetWeek = this.state.weeks.find((week) => week.id === createdId);
        }
        if (targetWeek) {
            this.state.activeWeekId = targetWeek.id;
            await this.loadWeekContext();
        }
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
        if (!this.state.employees.length || !this.state.activeWeek?.week_start) {
            return;
        }
        const preferredBarman = this.state.employees.find((employee) =>
            ((employee.job_id && employee.job_id[1]) || "").toLowerCase().includes("barman")
        );
        const targetEmployee = preferredBarman || this.state.employees[0];
        this.openModal(null, {
            employee_id: String(targetEmployee.id),
            role: (targetEmployee.job_id && targetEmployee.job_id[1]) || "Equipe",
            date: this.state.activeWeek.week_start,
            start_hour: 10,
            end_hour: 11,
            state: "proposed",
        });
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

    openModal(entry, draft) {
        const baseDraft = draft || {
            employee_id: entry?.employee_id ? String(entry.employee_id[0]) : "",
            role: entry?.role || "",
            date: entry?.date || this.state.activeWeek?.week_start || "",
            start_hour: entry?.start_hour ?? 10,
            end_hour: entry?.end_hour ?? 11,
            state: entry?.state || "proposed",
        };
        this.state.modal = {
            open: true,
            saving: false,
            confirmDelete: false,
            entryId: entry?.id || null,
            draft: baseDraft,
        };
    }

    onEntryClick(ev, shift) {
        ev.stopPropagation();
        this.openModal(shift);
    }

    closeModal() {
        if (this.state.modal.saving) {
            return;
        }
        this.state.modal.open = false;
    }

    setModalField(field, value) {
        this.state.modal.draft[field] = value;
    }

    setPanelPage(page) {
        this.state.panelPage = page;
    }

    async saveModal() {
        if (this.state.modal.saving || !this.state.activeWeekId) {
            return;
        }
        const draft = this.state.modal.draft;
        if (!draft.employee_id || !draft.date) {
            return;
        }
        this.state.modal.saving = true;
        try {
            const values = {
                week_id: this.state.activeWeekId,
                employee_id: Number(draft.employee_id),
                role: draft.role || "Equipe",
                date: draft.date,
                start_hour: Number(draft.start_hour),
                end_hour: Number(draft.end_hour),
                state: draft.state || "proposed",
            };
            if (this.state.modal.entryId) {
                await this.orm.write("refuge.schedule.shift", [this.state.modal.entryId], values);
            } else {
                await this.orm.create("refuge.schedule.shift", [values]);
            }
            this.state.modal.open = false;
            await this.loadWeekContext();
        } finally {
            this.state.modal.saving = false;
        }
    }

    async deleteModal() {
        if (!this.state.modal.entryId || this.state.modal.saving) {
            return;
        }
        this.state.modal.saving = true;
        try {
            await this.orm.unlink("refuge.schedule.shift", [this.state.modal.entryId]);
            this.state.modal.open = false;
            await this.loadWeekContext();
        } finally {
            this.state.modal.saving = false;
        }
    }
}

registry.category("actions").add("refuge_barman_dashboard", RefugeBarmanDashboard);
registry.category("actions").add("refuge_schedule_dashboard", RefugeScheduleDashboard);
