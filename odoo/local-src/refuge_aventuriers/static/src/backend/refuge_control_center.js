/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, useState } from "@odoo/owl";

export class RefugeControlCenter extends Component {
    static template = "refuge_aventuriers.RefugeControlCenter";

    setup() {
        this.orm = useService("orm");
        this.toastSequence = 0;
        this.state = useState({
            loading: true,
            tab: "overview",
            orderFilter: "all",
            stockFilter: "all",
            customerFilter: "all",
            activeWeekId: null,
            toasts: [],
            planningPage: "availability",
            modal: {
                open: false,
                saving: false,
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
            payload: this.emptyPayload(),
        });
        onWillStart(() => this.loadApp());
    }

    emptyPayload() {
        return {
            stats: {},
            current_week: null,
            weeks: [],
            orders: [],
            tables: [],
            products: [],
            customers: [],
            suppliers: [],
            employees: [],
            shifts: [],
            opening_slots: [],
        };
    }

    get tabs() {
        return [
            { id: "overview", label: "Vue d'ensemble", icon: "fa-compass" },
            { id: "orders", label: "Commandes", icon: "fa-glass-water" },
            { id: "tables", label: "Tables", icon: "fa-table-list" },
            { id: "stock", label: "Stock", icon: "fa-boxes-stacked" },
            { id: "customers", label: "Clients", icon: "fa-users" },
            { id: "team", label: "Equipe", icon: "fa-user-group" },
            { id: "planning", label: "Planning", icon: "fa-calendar-days" },
        ];
    }

    get statCards() {
        const stats = this.state.payload.stats || {};
        return [
            { label: "Commandes en attente", value: stats.pending_orders || 0, tone: "amber" },
            { label: "En preparation", value: stats.preparing_orders || 0, tone: "gold" },
            { label: "Tables actives", value: stats.active_tables || 0, tone: "forest" },
            { label: "Stocks a surveiller", value: stats.low_stock_products || 0, tone: "coral" },
            { label: "Clients fidelises", value: stats.loyalty_clients || 0, tone: "night" },
            {
                label: "Heures non couvertes",
                value: `${Number(stats.uncovered_hours || 0).toFixed(1)} h`,
                tone: "plum",
            },
        ];
    }

    get currentWeek() {
        return this.state.payload.current_week || null;
    }

    get filteredOrders() {
        if (this.state.orderFilter === "all") {
            return this.state.payload.orders;
        }
        return this.state.payload.orders.filter((order) => order.state === this.state.orderFilter);
    }

    get stockCategories() {
        return ["all", ...new Set(this.state.payload.products.map((product) => product.category))];
    }

    get filteredProducts() {
        const products = this.state.payload.products || [];
        if (this.state.stockFilter === "all") {
            return products;
        }
        if (this.state.stockFilter === "low") {
            return products.filter((product) => product.low_stock);
        }
        return products.filter((product) => product.category === this.state.stockFilter);
    }

    get filteredCustomers() {
        const customers = this.state.payload.customers || [];
        if (this.state.customerFilter === "all") {
            return customers;
        }
        if (this.state.customerFilter === "vip") {
            return customers.filter((customer) => customer.points >= 200);
        }
        if (this.state.customerFilter === "active") {
            return customers.filter((customer) => customer.points >= 50);
        }
        return customers;
    }

    get lowStockPreview() {
        return (this.state.payload.products || []).filter((product) => product.low_stock).slice(0, 6);
    }

    get topCustomers() {
        return (this.state.payload.customers || []).slice(0, 5);
    }

    get overviewOrders() {
        return (this.state.payload.orders || []).slice(0, 6);
    }

    async loadApp(silent = false) {
        if (!silent) {
            this.state.loading = true;
        }
        const payload = await this.orm.call("refuge.app.service", "get_app_payload", [this.state.activeWeekId || false]);
        this.state.payload = payload;
        this.state.activeWeekId = payload.active_week_id || payload.weeks[0]?.id || null;
        this.state.loading = false;
    }

    async refresh() {
        await this.loadApp(true);
        this.addToast("Donnees rafraichies.", "success");
    }

    selectTab(tabId) {
        this.state.tab = tabId;
    }

    setOrderFilter(filter) {
        this.state.orderFilter = filter;
    }

    setStockFilter(filter) {
        this.state.stockFilter = filter;
    }

    setCustomerFilter(filter) {
        this.state.customerFilter = filter;
    }

    async setOrderState(order, targetState) {
        await this.orm.call("refuge.app.service", "set_order_state", [order.id, targetState]);
        await this.loadApp(true);
        this.addToast(`Commande ${order.name} mise a jour.`, "success");
    }

    async copyUrl(url) {
        if (!url) {
            return;
        }
        if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(url);
            this.addToast("Lien copie dans le presse-papiers.", "success");
            return;
        }
        this.addToast(`Lien public: ${url}`, "info");
    }

    openUrl(url) {
        if (!url) {
            return;
        }
        window.open(url, "_blank", "noopener");
    }

    async selectWeek(event) {
        this.state.activeWeekId = Number(event.target.value);
        await this.loadApp(true);
    }

    async generateWeek() {
        if (!this.state.activeWeekId) {
            return;
        }
        await this.orm.call("refuge.schedule.week", "action_generate_proposal", [[this.state.activeWeekId]]);
        await this.loadApp(true);
        this.addToast("Planning genere.", "success");
    }

    async validateWeek() {
        if (!this.state.activeWeekId) {
            return;
        }
        await this.orm.call("refuge.schedule.week", "action_validate", [[this.state.activeWeekId]]);
        await this.loadApp(true);
        this.addToast("Planning valide.", "success");
    }

    getAvailability(employee, weekday) {
        return employee.availability_map?.[String(weekday)] || null;
    }

    availabilityBadge(employee, weekday) {
        const info = this.getAvailability(employee, weekday);
        if (!info) {
            return "X";
        }
        return {
            available: "O",
            on_request: "~",
            unavailable: "X",
        }[info.availability];
    }

    availabilityTone(employee, weekday) {
        const info = this.getAvailability(employee, weekday);
        return info?.availability || "unavailable";
    }

    async changeAvailability(employeeId, weekday, event) {
        const employee = this.state.payload.employees.find((item) => item.id === employeeId);
        const current = this.getAvailability(employee, weekday);
        const values = {
            employee_id: employeeId,
            weekday: String(weekday),
            availability: event.target.value,
        };
        if (current?.id) {
            await this.orm.write("refuge.employee.availability", [current.id], values);
        } else {
            await this.orm.create("refuge.employee.availability", [values]);
        }
        await this.loadApp(true);
    }

    async addShift() {
        const employee = this.state.payload.employees[0];
        const week = this.currentWeek;
        if (!employee || !week) {
            return;
        }
        await this.orm.create("refuge.schedule.shift", [
            {
                week_id: this.state.activeWeekId,
                employee_id: employee.id,
                date: week.week_start,
                role: employee.job_label || "Equipe",
                start_hour: 10,
                end_hour: 17.5,
                state: "proposed",
            },
        ]);
        await this.loadApp(true);
    }

    get planningWeekDays() {
        if (!this.currentWeek?.week_start) {
            return [];
        }
        const monday = new Date(`${this.currentWeek.week_start}T00:00:00`);
        return [0, 1, 2, 3, 4, 5, 6].map((offset) => {
            const current = new Date(monday);
            current.setDate(monday.getDate() + offset);
            return {
                weekday: (offset + 1) % 7,
                date: current.toISOString().slice(0, 10),
                label: new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "2-digit", month: "2-digit" }).format(
                    current
                ),
            };
        });
    }

    slotsForWeekday(weekday) {
        return (this.state.payload.opening_slots || []).filter((slot) => Number(slot.weekday) === Number(weekday));
    }

    shiftsForDay(date) {
        return (this.state.payload.shifts || []).filter((shift) => shift.date === date);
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

    planningHours() {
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
            "rfcc-time-calendar__event--blue",
            "rfcc-time-calendar__event--green",
            "rfcc-time-calendar__event--orange",
            "rfcc-time-calendar__event--purple",
            "rfcc-time-calendar__event--teal",
        ];
        const idx = (shift.employee_id || shift.id || 0) % colors.length;
        return colors[idx];
    }

    shiftColorClass(shift) {
        const colors = [
            "rfcc-time-calendar__event--blue",
            "rfcc-time-calendar__event--green",
            "rfcc-time-calendar__event--orange",
            "rfcc-time-calendar__event--purple",
            "rfcc-time-calendar__event--teal",
        ];
        const idx = (shift.employee_id || shift.id || 0) % colors.length;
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

    async addShiftOnSlot(date, slot) {
        const employee = (this.state.payload.employees || []).find((entry) =>
            (entry.job_label || "").toLowerCase().includes("barman")
        ) || this.state.payload.employees[0];
        if (!employee || !this.state.activeWeekId) {
            return;
        }
        this.openModal(null, {
            employee_id: String(employee.id),
            role: employee.job_label || "Equipe",
            date,
            start_hour: slot.start_hour,
            end_hour: slot.end_hour,
            state: "proposed",
        });
    }

    onCalendarSlotClick(ev, day) {
        const slotContainer = ev.currentTarget.getBoundingClientRect();
        const relativeY = Math.max(0, Math.min(ev.clientY - slotContainer.top, slotContainer.height));
        const totalMinutes = ((relativeY / slotContainer.height) * (25 - 10) * 60);
        const rounded = Math.round(totalMinutes / 30) * 30;
        const startHour = 10 + (rounded / 60);
        const endHour = Math.min(startHour + 1, 25);
        const employee = (this.state.payload.employees || []).find((entry) =>
            (entry.job_label || "").toLowerCase().includes("barman")
        ) || this.state.payload.employees[0];
        if (!employee) {
            return;
        }
        this.openModal(null, {
            employee_id: String(employee.id),
            role: employee.job_label || "Equipe",
            date: day.date,
            start_hour: startHour,
            end_hour: endHour,
            state: "proposed",
        });
    }

    openModal(shift, draft) {
        const baseDraft = draft || {
            employee_id: shift?.employee_id ? String(shift.employee_id) : "",
            role: shift?.role || "",
            date: shift?.date || this.currentWeek?.week_start || "",
            start_hour: shift?.start_hour ?? 10,
            end_hour: shift?.end_hour ?? 11,
            state: shift?.state || "proposed",
        };
        this.state.modal = {
            open: true,
            saving: false,
            entryId: shift?.id || null,
            draft: baseDraft,
        };
    }

    onCalendarEntryClick(ev, shift) {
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

    setPlanningPage(page) {
        this.state.planningPage = page;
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
            await this.loadApp(true);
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
            await this.loadApp(true);
        } finally {
            this.state.modal.saving = false;
        }
    }

    async updateShift(shiftId, fieldName, event) {
        const rawValue = event.target.value;
        const value = ["start_hour", "end_hour"].includes(fieldName)
            ? Number(rawValue)
            : fieldName === "employee_id"
              ? Number(rawValue)
              : rawValue;
        await this.orm.write("refuge.schedule.shift", [shiftId], { [fieldName]: value });
        await this.loadApp(true);
    }

    async deleteShift(shiftId) {
        await this.orm.unlink("refuge.schedule.shift", [shiftId]);
        await this.loadApp(true);
    }

    addToast(message, tone = "info") {
        const id = ++this.toastSequence;
        this.state.toasts.push({ id, message, tone });
        window.setTimeout(() => this.removeToast(id), 3200);
    }

    removeToast(toastId) {
        const index = this.state.toasts.findIndex((toast) => toast.id === toastId);
        if (index >= 0) {
            this.state.toasts.splice(index, 1);
        }
    }

    formatCurrency(value) {
        return new Intl.NumberFormat("fr-FR", {
            style: "currency",
            currency: "EUR",
        }).format(value || 0);
    }

    formatCompactCurrency(value) {
        return this.formatCurrency(value).replace(/\s/g, " ");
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

    formatDate(value) {
        if (!value) {
            return "";
        }
        return new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium" }).format(new Date(value));
    }

    categoryLabel(category) {
        return {
            all: "Tous",
            low: "Alerte stock",
            biere: "Bieres",
            vin_rouge: "Vins rouges",
            vin_blanc: "Vins blancs",
            cocktail: "Cocktails",
            alcool_fort: "Alcools forts",
            soft: "Softs",
            ingredient: "Ingredients",
            autre: "Autres",
        }[category] || category;
    }

    customerTier(points) {
        if (points >= 200) {
            return "Boisson offerte";
        }
        if (points >= 100) {
            return "Palier 10 %";
        }
        if (points >= 50) {
            return "Palier 5 %";
        }
        return "Decouverte";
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

    formatHour(value) {
        const hour = Math.floor(value) % 24;
        const minutes = Math.round((value % 1) * 60);
        return `${String(hour).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;
    }
}

registry.category("actions").add("refuge_control_center", RefugeControlCenter);
