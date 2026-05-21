/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { RefugeOrderPanel } from "../app/refuge_order";
import { refugeApiCall } from "../app/refuge_api";
import { generateRefugePlanningVariants } from "./planning_generator";

function mondayOf(date) {
    const d = new Date(date);
    const day = (d.getDay() + 6) % 7;
    d.setDate(d.getDate() - day);
    return d;
}

function pad(value) {
    return String(value).padStart(2, "0");
}

function formatLocalDate(dateObj) {
    return `${dateObj.getFullYear()}-${pad(dateObj.getMonth() + 1)}-${pad(dateObj.getDate())}`;
}

const ORDER_LINES_PREVIEW_COUNT = 4;

function parseLocalDate(dateText) {
    if (!dateText) {
        return new Date();
    }
    const [year, month, day] = dateText.split("-").map(Number);
    return new Date(year, (month || 1) - 1, day || 1);
}

const CALENDAR_START_HOUR = 10;
const CALENDAR_END_HOUR_DEFAULT = 25;

function slotHourFromClock(clockHour, endsNextDay) {
    const hour = Number(clockHour);
    if (Number.isNaN(hour)) {
        return 18;
    }
    if (endsNextDay && hour < 12) {
        return hour + 24;
    }
    return hour;
}

function clockHourFromSlot(slotHour) {
    const hour = Number(slotHour);
    if (Number.isNaN(hour)) {
        return 18;
    }
    if (hour > 24) {
        return hour - 24;
    }
    return hour;
}

function shiftEndsNextDay(slotHour) {
    return Number(slotHour) > 24.001;
}
const CALENDAR_PX_PER_HOUR = 40;
const MOBILE_LAYOUT_BREAKPOINT = 1024;

export class RefugeControlCenter extends Component {
    static template = "refuge_aventuriers.RefugeControlCenter";
    static components = { RefugeOrderPanel };
    /** Evite l'avertissement Owl en dev lorsque warnIfNoStaticProps est active dans main.js */
    static props = {};
    orderLinesPreviewCount = ORDER_LINES_PREVIEW_COUNT;

    setup() {
        this.orm = useService("orm");
        this.rpc = useService("rpc");
        this.toastSequence = 0;
        const urlParams = new URLSearchParams(window.location.search);
        const orderToken = urlParams.get("table") || "";
        const urlTab = urlParams.get("tab") || "";
        this.state = useState({
            loading: true,
            tab: orderToken ? "order" : urlTab || "tables",
            orderFilter: "all",
            expandedOrderLines: {},
            stockFilter: "all",
            stockView: "products",
            stockPage: 1,
            stockPageSize: 24,
            userMenuOpen: false,
            mobileAuthOpen: false,
            mobileDrawerOpen: false,
            isMobileViewport: false,
            calendarMobileDayIndex: 0,
            customerFilter: "all",
            activeWeekId: null,
            calendarWeekStart: formatLocalDate(mondayOf(new Date())),
            orderToken,
            orderTableName: "",
            auth: {
                panel: "login",
                email: "",
                password: "",
                name: "",
                phone: "",
                submitting: false,
            },
            toasts: [],
            isDragging: false,
            dragPreview: null,
            resizePreview: null,
            staffProfile: {
                saving: false,
                passwordSaving: false,
                passwordFormOpen: false,
                draft: {
                    first_name: "",
                    last_name: "",
                    email: "",
                    private_phone: "",
                    preferred_start: 10,
                    preferred_end: 18,
                    preferred_ends_next_day: false,
                    current_password: "",
                    new_password: "",
                    new_password_confirm: "",
                },
            },
            modal: {
                open: false,
                readOnly: false,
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
            loadError: null,
            calendarMenuOpen: false,
        });
        this.resizeSession = null;
        this.shiftInteracting = null;
        this.suppressEntryClick = false;
        this.skipNextColumnClick = false;
        this._dragOverRaf = null;
        this._pendingDragDay = null;
        this.onResizeMoveBound = (ev) => this.onResizeMove(ev);
        this.onResizeEndBound = () => this.onResizeEnd();
        this._onDocumentClickBound = (ev) => this.onDocumentClick(ev);
        this._onResizeBound = () => this.updateMobileViewport();
        onMounted(() => {
            document.addEventListener("click", this._onDocumentClickBound);
            window.addEventListener("resize", this._onResizeBound);
            this.updateMobileViewport();
            this.syncCalendarMobileDayToToday();
        });
        onWillStart(async () => {
            await this.loadApp();
            if (this.isStaffRole) {
                this._staffPoll = window.setInterval(() => {
                    if (["orders", "calendar"].includes(this.state.tab)) {
                        this.loadApp(true);
                    }
                }, 5000);
            }
        });
        onWillUnmount(() => {
            document.removeEventListener("click", this._onDocumentClickBound);
            window.removeEventListener("resize", this._onResizeBound);
            window.removeEventListener("pointermove", this.onResizeMoveBound);
            window.removeEventListener("pointerup", this.onResizeEndBound);
            window.removeEventListener("pointercancel", this.onResizeEndBound);
            if (this._dragOverRaf) {
                cancelAnimationFrame(this._dragOverRaf);
            }
            if (this._staffPoll) {
                window.clearInterval(this._staffPoll);
            }
        });
    }

    emptyPayload() {
        return {
            role: "guest",
            session: { role: "guest", uid: false, is_public: true },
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
            { id: "overview", label: "Vue d'ensemble", shortLabel: "Accueil", icon: "fa-compass" },
            { id: "orders", label: "Commandes", shortLabel: "Cmd", icon: "fa-glass-water" },
            { id: "tables", label: "Tables", shortLabel: "Tables", icon: "fa-table-list" },
            { id: "order", label: "Commander", shortLabel: "Menu", icon: "fa-utensils" },
            { id: "profile", label: "Mon profil", shortLabel: "Profil", icon: "fa-user" },
            { id: "stock", label: "Stock", shortLabel: "Stock", icon: "fa-boxes-stacked" },
            { id: "customers", label: "Clients", shortLabel: "Clients", icon: "fa-users" },
            { id: "team", label: "Equipe", shortLabel: "Equipe", icon: "fa-user-group" },
            { id: "calendar", label: "Calendrier", shortLabel: "Agenda", icon: "fa-calendar-days" },
        ];
    }

    get role() {
        return this.state.payload?.session?.role || this.state.payload?.role || "guest";
    }

    get showTableStaffTools() {
        return this.role === "employee" || this.role === "admin";
    }

    get visibleTabs() {
        const byRole = {
            guest: ["tables", "order"],
            client: ["tables", "order", "profile"],
            employee: ["orders", "calendar", "team", "tables", "profile"],
            admin: ["overview", "orders", "calendar", "team", "tables", "stock", "customers", "profile"],
        };
        const allowed = new Set(byRole[this.role] || byRole.guest);
        return this.tabs.filter((tab) => allowed.has(tab.id));
    }

    get navigationTabs() {
        const hiddenFromNav = new Set(["profile"]);
        return this.visibleTabs.filter((tab) => !hiddenFromNav.has(tab.id));
    }

    get activeTabLabel() {
        const tab = this.visibleTabs.find((t) => t.id === this.state.tab) || this.tabs.find((t) => t.id === this.state.tab);
        return tab ? tab.label : "Refuge";
    }

    get sessionProfile() {
        return this.state.payload?.session?.profile || null;
    }

    get staffProfile() {
        return this.state.payload?.session?.staff_profile || null;
    }

    get profileOrders() {
        return this.sessionProfile?.orders || [];
    }

    get isLoggedIn() {
        return Boolean(this.state.payload?.session?.uid);
    }

    get canEditCalendar() {
        return this.role === "admin";
    }

    get canEditTeam() {
        return this.role === "admin";
    }

    get canManagePlanning() {
        return this.role === "admin";
    }

    get isModalReadOnly() {
        return Boolean(this.state.modal.readOnly);
    }

    get currentEmployeeId() {
        return Number(this.state.payload?.session?.employee_id || 0);
    }

    get isEmployeeView() {
        return this.role === "employee" && this.currentEmployeeId > 0;
    }

    get currentEmployee() {
        if (!this.currentEmployeeId) {
            return null;
        }
        return (this.state.payload?.employees || []).find(
            (employee) => Number(employee.id) === this.currentEmployeeId
        );
    }

    get canEditStaffProfile() {
        return this.isStaffRole && Boolean(this.staffProfile?.employee_id);
    }

    get showUserProfileMenu() {
        return Boolean(this.staffProfile) || Boolean(this.sessionProfile);
    }

    get displayUserName() {
        if (this.staffProfile && this.isStaffRole) {
            const draft = this.state.staffProfile.draft;
            const fullName = `${draft.first_name || ""} ${draft.last_name || ""}`.trim();
            if (fullName) {
                return fullName;
            }
        }
        return this.state.payload?.session?.name || "Utilisateur";
    }

    get userInitials() {
        const parts = this.displayUserName.trim().split(/\s+/).filter(Boolean);
        if (!parts.length) {
            return "?";
        }
        if (parts.length === 1) {
            return parts[0].slice(0, 2).toUpperCase();
        }
        return `${parts[0][0] || ""}${parts[parts.length - 1][0] || ""}`.toUpperCase();
    }

    get roleLabel() {
        if (this.role === "client") {
            return "Client fidelite";
        }
        if (this.role === "employee") {
            return "Employe";
        }
        if (this.role === "admin") {
            return "Administrateur";
        }
        return "";
    }

    get isStaffRole() {
        return this.role === "employee" || this.role === "admin";
    }

    get currentWeekInfo() {
        return this.state.payload?.current_week || null;
    }

    get calendarWeekLabel() {
        const monday = parseLocalDate(this.state.calendarWeekStart);
        const sunday = new Date(monday);
        sunday.setDate(monday.getDate() + 6);
        return `${this.formatDate(this.state.calendarWeekStart)} – ${this.formatDate(formatLocalDate(sunday))}`;
    }

    get orderCustomerName() {
        return this.sessionProfile?.name || "";
    }

    get orderTableName() {
        return this.state.orderTableName;
    }

    get isClientLoggedIn() {
        return this.role === "client" && this.isLoggedIn;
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

    get stockPageCount() {
        const total = this.filteredProducts.length;
        if (!total) {
            return 1;
        }
        return Math.ceil(total / this.state.stockPageSize);
    }

    get paginatedProducts() {
        const page = Math.min(Math.max(this.state.stockPage, 1), this.stockPageCount);
        const start = (page - 1) * this.state.stockPageSize;
        return this.filteredProducts.slice(start, start + this.state.stockPageSize);
    }

    get stockPaginationLabel() {
        const total = this.filteredProducts.length;
        if (!total) {
            return "Aucun produit";
        }
        const page = Math.min(Math.max(this.state.stockPage, 1), this.stockPageCount);
        const start = (page - 1) * this.state.stockPageSize + 1;
        const end = Math.min(page * this.state.stockPageSize, total);
        return `${start}–${end} sur ${total} produits`;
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
        return (this.state.payload.orders || []).slice(0, 8);
    }

    get overviewRefreshLabel() {
        const raw = this.state.payload?.generated_at;
        return raw ? this.formatDateTime(raw) : "—";
    }

    get overviewKpis() {
        const stats = this.state.payload?.stats || {};
        return [
            { id: "pending", label: "En attente", value: stats.pending_orders || 0, tone: "amber", hint: "Commandes a prendre en charge" },
            { id: "preparing", label: "En preparation", value: stats.preparing_orders || 0, tone: "gold", hint: "En cours en cuisine / bar" },
            { id: "ready", label: "Pretes", value: stats.ready_orders || 0, tone: "forest", hint: "A servir en salle" },
            { id: "tables", label: "Tables actives", value: stats.active_tables || 0, tone: "night", hint: "Tables avec commande en cours" },
            { id: "stock", label: "Stocks critiques", value: stats.low_stock_products || 0, tone: "coral", hint: "Produits sous le seuil minimum" },
            { id: "loyalty", label: "Clients actifs", value: stats.loyalty_clients || 0, tone: "plum", hint: "Fidelite (50 pts et +)" },
        ];
    }

    get overviewUncoveredHours() {
        return Number(this.currentWeek?.uncovered_hours || 0);
    }

    get overviewTeamRows() {
        return (this.state.payload?.employees || []).map((employee) => ({
            ...employee,
            hours_ratio: employee.weekly_hours
                ? Math.min(100, Math.round((employee.shift_hours / employee.weekly_hours) * 100))
                : 0,
        }));
    }

    get teamWeekdays() {
        return [0, 1, 2, 3, 4, 5, 6];
    }

    onOverviewKpiClick(kpiId) {
        const routes = {
            pending: () => {
                this.setOrderFilter("pending");
                this.selectTab("orders");
            },
            preparing: () => {
                this.setOrderFilter("preparing");
                this.selectTab("orders");
            },
            ready: () => {
                this.setOrderFilter("ready");
                this.selectTab("orders");
            },
            tables: () => this.selectTab("tables"),
            stock: () => {
                this.setStockFilter("low");
                this.selectTab("stock");
            },
            loyalty: () => {
                this.setCustomerFilter("active");
                this.selectTab("customers");
            },
        };
        routes[kpiId]?.();
    }

    availabilityFullLabel(employee, weekday) {
        const code = this.availabilityBadge(employee, weekday);
        return (
            {
                "✓": "Disponible",
                "~": "Sur demande",
                "✕": "Indisponible",
            }[code] || "Indisponible"
        );
    }

    weekdayFullLabel(day) {
        return (
            {
                0: "Lundi",
                1: "Mardi",
                2: "Mercredi",
                3: "Jeudi",
                4: "Vendredi",
                5: "Samedi",
                6: "Dimanche",
            }[Number(day)] || ""
        );
    }

    weekStateLabel(state) {
        return (
            {
                draft: "Brouillon",
                validated: "Validee",
                archived: "Archivee",
            }[state] || state
        );
    }

    async loadApp(silent = false) {
        if (!silent) {
            this.state.loading = true;
        }
        this.state.loadError = null;
        try {
            const payload = await refugeApiCall("get_app_payload", [this.state.calendarWeekStart]);
            this.state.payload = payload;
            this.state.activeWeekId = payload.active_week_id || null;
            if (payload.calendar_week_start) {
                this.state.calendarWeekStart = String(payload.calendar_week_start).split("T")[0];
            }
            if (this.state.orderToken) {
                const table = (payload.tables || []).find((item) => item.token === this.state.orderToken);
                if (table) {
                    this.state.orderTableName = table.name;
                }
            }
            if (!this.visibleTabs.some((tab) => tab.id === this.state.tab)) {
                this.state.tab = this.visibleTabs[0]?.id || "tables";
            }
            this.syncStaffProfileDraft();
        } catch (error) {
            console.error("Refuge app load failed:", error);
            this.state.loadError = "Impossible de charger l'application. Rechargez la page.";
            this.state.payload = {
                ...this.emptyPayload(),
                role: "guest",
                session: { role: "guest", uid: false, is_public: true },
            };
            this.state.tab = "tables";
        } finally {
            this.state.loading = false;
        }
    }

    async refresh() {
        await this.loadApp(true);
        this.addToast("Donnees rafraichies.", "success");
    }

    selectTab(tabId) {
        this.state.tab = tabId;
        this.state.userMenuOpen = false;
        this.closeMobileDrawer();
    }

    updateMobileViewport() {
        this.state.isMobileViewport = window.innerWidth < MOBILE_LAYOUT_BREAKPOINT;
        if (!this.state.isMobileViewport) {
            this.state.mobileDrawerOpen = false;
        }
    }

    toggleMobileDrawer() {
        this.state.mobileDrawerOpen = !this.state.mobileDrawerOpen;
        if (this.state.mobileDrawerOpen) {
            this.state.userMenuOpen = false;
        }
    }

    closeMobileDrawer() {
        this.state.mobileDrawerOpen = false;
    }

    syncCalendarMobileDayToToday() {
        const today = formatLocalDate(new Date());
        const days = this.planningWeekDays;
        const index = days.findIndex((day) => day.date === today);
        this.state.calendarMobileDayIndex = index >= 0 ? index : 0;
    }

    selectCalendarMobileDay(index) {
        const days = this.planningWeekDays;
        if (!days.length) {
            return;
        }
        this.state.calendarMobileDayIndex = Math.min(Math.max(Number(index), 0), days.length - 1);
    }

    moveCalendarMobileDay(direction) {
        const days = this.planningWeekDays;
        if (!days.length) {
            return;
        }
        const next = this.state.calendarMobileDayIndex + Number(direction);
        if (next < 0 || next >= days.length) {
            return;
        }
        this.state.calendarMobileDayIndex = next;
    }

    onDocumentClick(ev) {
        if (this.state.userMenuOpen) {
            const inUserMenu = ev.target.closest(".rfcc-sidebar__user-wrap, .rfcc-topbar__account--mobile");
            if (!inUserMenu) {
                this.state.userMenuOpen = false;
            }
        }
        if (this.state.mobileDrawerOpen) {
            const inDrawer = ev.target.closest(".rfcc-sidebar, .rfcc-topbar__burger");
            if (!inDrawer) {
                this.closeMobileDrawer();
            }
        }
    }

    toggleUserMenu() {
        this.state.userMenuOpen = !this.state.userMenuOpen;
    }

    closeUserMenu() {
        this.state.userMenuOpen = false;
    }

    openMobileAuth() {
        this.state.mobileAuthOpen = true;
        this.state.auth.panel = "login";
    }

    closeMobileAuth() {
        this.state.mobileAuthOpen = false;
    }

    goToUserProfile() {
        this.closeUserMenu();
        this.closeMobileAuth();
        this.selectTab("profile");
    }

    getLoginRedirectUrl() {
        const params = new URLSearchParams(window.location.search);
        const redirect = params.get("redirect");
        if (redirect) {
            return redirect;
        }
        if (this.role === "employee" || this.role === "admin") {
            return "/web";
        }
        return "/refuge/app";
    }

    setOrderFilter(filter) {
        this.state.orderFilter = filter;
    }

    needsOrderLinesToggle(order) {
        return (order.lines || []).length > ORDER_LINES_PREVIEW_COUNT;
    }

    isOrderLinesExpanded(orderId) {
        return Boolean(this.state.expandedOrderLines[orderId]);
    }

    toggleOrderLines(orderId) {
        this.state.expandedOrderLines[orderId] = !this.state.expandedOrderLines[orderId];
    }

    visibleOrderLines(order) {
        const lines = order.lines || [];
        if (!this.needsOrderLinesToggle(order) || this.isOrderLinesExpanded(order.id)) {
            return lines;
        }
        return lines.slice(0, ORDER_LINES_PREVIEW_COUNT);
    }

    setStockFilter(filter) {
        this.state.stockFilter = filter;
        this.state.stockPage = 1;
    }

    setStockView(view) {
        this.state.stockView = view;
        if (view === "products") {
            this.state.stockPage = 1;
        }
    }

    setStockPage(page) {
        const next = Math.min(Math.max(Number(page) || 1, 1), this.stockPageCount);
        this.state.stockPage = next;
    }

    setCustomerFilter(filter) {
        this.state.customerFilter = filter;
    }

    async setOrderState(order, targetState) {
        const previousState = order.state;
        order.state = targetState;
        try {
            await refugeApiCall("set_order_state", [order.id, targetState]);
            await this.loadApp(true);
            this.addToast(`Commande ${order.name} : ${this.orderStateLabel(targetState)}.`, "success");
        } catch (error) {
            order.state = previousState;
            this.addToast(this.extractOdooError(error), "info");
        }
    }

    extractOdooError(error) {
        return error?.data?.message || error?.message || "Operation impossible.";
    }

    buildShiftValues(shiftLike) {
        const endsNextDay = Boolean(
            shiftLike.end_ends_next_day ?? shiftEndsNextDay(shiftLike.end_hour)
        );
        const endClock = shiftLike.end_clock_hour ?? clockHourFromSlot(shiftLike.end_hour);
        return {
            week_id: this.state.activeWeekId,
            employee_id: Number(shiftLike.employee_id),
            role: shiftLike.role || "Equipe",
            date: shiftLike.date,
            start_hour: Number(shiftLike.start_hour),
            end_hour: slotHourFromClock(endClock, endsNextDay),
            state: shiftLike.state || "proposed",
        };
    }

    normalizeShiftDraft(draft) {
        const endSlot = Number(draft.end_hour ?? 18);
        const endsNextDay = draft.end_ends_next_day ?? shiftEndsNextDay(endSlot);
        const endClock = draft.end_clock_hour ?? clockHourFromSlot(endSlot);
        return {
            ...draft,
            end_ends_next_day: endsNextDay,
            end_clock_hour: endClock,
            end_hour: slotHourFromClock(endClock, endsNextDay),
        };
    }

    async validateShiftValues(values, shiftId = false) {
        return this.orm.call("refuge.app.service", "validate_shift", [values, shiftId]);
    }

    async persistShift(values, shiftId = false) {
        return this.orm.call("refuge.app.service", "save_shift", [values, shiftId]);
    }

    async checkShiftLegal(values, shiftId = false) {
        const result = await this.validateShiftValues(values, shiftId);
        if (!result?.ok) {
            this.addToast(result.message, "info");
            return false;
        }
        return true;
    }

    get calendarPlanningActions() {
        const actions = [
            {
                id: "generate",
                label: "Generer",
                description:
                    "Tire aleatoirement plusieurs plannings valides (disponibilites, preferences, 24 h/sem., 10 h/jour, 11 h de repos). Recliquer pour un nouveau lot.",
                tone: "ghost",
            },
        ];
        actions.push(
            {
                id: "template",
                label: "Reprendre le modele",
                description:
                    "Efface les creneaux de la semaine et recopie l'emploi du temps type (societe). Ignore si la semaine est marquee personnalisee.",
                tone: "ghost",
            },
            {
                id: "validate",
                label: "Valider",
                description:
                    "Passe la semaine en etat valide (planning fige cote metier, sans modifier les horaires).",
                tone: "success",
            }
        );
        return actions;
    }

    get plannableEmployees() {
        return this.state.payload?.employees || [];
    }

    toggleCalendarMenu() {
        this.state.calendarMenuOpen = !this.state.calendarMenuOpen;
    }

    async runCalendarPlanningAction(actionId) {
        if (actionId === "generate") {
            await this.generatePlanningWeek();
        } else if (actionId === "template") {
            await this.applyTemplateToWeek();
        } else if (actionId === "validate") {
            await this.validatePlanningWeek();
        }
    }

    closeCalendarMenu() {
        this.state.calendarMenuOpen = false;
    }

    buildPlanningWeekDates() {
        const dates = {};
        for (const day of this.planningWeekDays) {
            dates[day.weekday] = day.date;
        }
        return dates;
    }

    async generatePlanningWeek() {
        try {
            const employees = this.plannableEmployees;
            const slots = this.state.payload?.opening_slots || [];
            if (!employees.length || !slots.length) {
                this.addToast("Employes ou creneaux d'ouverture manquants.", "info");
                return;
            }
            const variants = generateRefugePlanningVariants(
                employees,
                slots,
                this.buildPlanningWeekDates(),
                12
            );
            if (!variants.length) {
                this.addToast(
                    "Aucun planning complet possible : verifiez les disponibilites (O/X/~), les 24 h/sem. et le repos de 11 h entre shifts.",
                    "danger"
                );
                return;
            }
            const result = await refugeApiCall("apply_client_generated_planning", [
                this.state.calendarWeekStart,
                variants,
            ]);
            this.closeCalendarMenu();
            await this.loadApp(true);
            const uncovered = Number(result?.uncovered_hours || 0);
            let message = "Planning genere. Recliquez sur Generer pour un autre tirage.";
            if (uncovered > 0.01) {
                message += ` ${uncovered.toFixed(1)} h non couvertes.`;
            }
            this.addToast(message, uncovered > 0 ? "info" : "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "danger");
        }
    }

    async validatePlanningWeek() {
        try {
            await refugeApiCall("validate_planning_week", [this.state.calendarWeekStart]);
            this.closeCalendarMenu();
            await this.loadApp(true);
            this.addToast("Semaine validee.", "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "danger");
        }
    }

    async applyTemplateToWeek() {
        try {
            await refugeApiCall("apply_template_to_week", [this.state.calendarWeekStart]);
            this.closeCalendarMenu();
            await this.loadApp(true);
            this.addToast("Modele hebdomadaire reapplique.", "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "danger");
        }
    }

    async saveWeekAsDefaultTemplate() {
        if (!this.canEditCalendar) {
            return;
        }
        const shiftCount = (this.state.payload.shifts || []).length;
        if (!shiftCount) {
            this.addToast("Aucun creneau sur cette semaine a enregistrer.", "info");
            return;
        }
        const label = this.calendarWeekLabel || "cette semaine";
        if (
            !window.confirm(
                `Enregistrer le planning de ${label} comme emploi du temps type par defaut ?\n\nLes futures semaines non personnalisees utiliseront ce modele via « Reprendre modele ».`
            )
        ) {
            return;
        }
        try {
            await refugeApiCall("save_week_as_default_template", [this.state.calendarWeekStart]);
            this.closeCalendarMenu();
            await this.loadApp(true);
            this.addToast("Planning enregistre comme modele par defaut.", "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "info");
        }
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

    async moveWeek(direction) {
        this.closeCalendarMenu();
        const monday = parseLocalDate(this.state.calendarWeekStart);
        monday.setDate(monday.getDate() + Number(direction) * 7);
        this.state.calendarWeekStart = formatLocalDate(monday);
        await this.loadApp(true);
        if (this.state.isMobileViewport) {
            const days = this.planningWeekDays;
            const idx = this.state.calendarMobileDayIndex;
            this.state.calendarMobileDayIndex = Math.min(idx, Math.max(days.length - 1, 0));
        }
    }

    async goToCurrentWeek() {
        this.closeCalendarMenu();
        this.state.calendarWeekStart = formatLocalDate(mondayOf(new Date()));
        await this.loadApp(true);
        this.syncCalendarMobileDayToToday();
    }

    async goToTodayDay() {
        const monday = formatLocalDate(mondayOf(new Date()));
        if (this.state.calendarWeekStart !== monday) {
            await this.goToCurrentWeek();
            return;
        }
        this.syncCalendarMobileDayToToday();
    }

    openTableOrder(table) {
        this.state.orderToken = table.token;
        this.state.orderTableName = table.name;
        const url = new URL(window.location.href);
        url.searchParams.set("table", table.token);
        window.history.replaceState({}, "", url);
        this.selectTab("order");
    }

    setAuthField(field, value) {
        this.state.auth[field] = value;
    }

    setAuthPanel(panel) {
        this.state.auth.panel = panel;
    }

    async login() {
        const { email, password } = this.state.auth;
        if (!email || !password) {
            return;
        }
        this.state.auth.submitting = true;
        try {
            await this.rpc("/web/session/authenticate", {
                db: session.db,
                login: email.trim(),
                password,
            });
            this.closeMobileAuth();
            const redirect = new URLSearchParams(window.location.search).get("redirect");
            if (redirect) {
                window.location.href = redirect;
            } else {
                window.location.reload();
            }
        } catch (_error) {
            this.addToast("Identifiants incorrects.", "info");
        } finally {
            this.state.auth.submitting = false;
        }
    }

    async register() {
        const { name, email, password, phone } = this.state.auth;
        if (!name || !email || !password) {
            return;
        }
        this.state.auth.submitting = true;
        try {
            await refugeApiCall("register_client", [name.trim(), email.trim(), password, phone]);
            await this.rpc("/web/session/authenticate", {
                db: session.db,
                login: email.trim(),
                password,
            });
            this.closeMobileAuth();
            const redirect = new URLSearchParams(window.location.search).get("redirect");
            if (redirect) {
                window.location.href = redirect;
            } else {
                window.location.reload();
            }
        } catch (error) {
            this.addToast(error?.data?.message || "Inscription impossible.", "info");
        } finally {
            this.state.auth.submitting = false;
        }
    }

    openOdooBackend() {
        this.closeUserMenu();
        window.location.href = "/web";
    }

    async logout() {
        this.closeUserMenu();
        await this.rpc("/web/session/destroy");
        if (this.isStaffRole) {
            window.location.href = "/";
            return;
        }
        const url = new URL(window.location.origin + "/refuge/app");
        if (this.state.orderToken) {
            url.searchParams.set("table", this.state.orderToken);
        }
        window.location.href = url.toString();
    }

    getAvailability(employee, weekday) {
        return employee.availability_map?.[String(weekday)] || null;
    }

    availabilityBadge(employee, weekday) {
        const info = this.getAvailability(employee, weekday);
        if (!info) {
            return "✕";
        }
        return {
            available: "✓",
            on_request: "~",
            unavailable: "✕",
        }[info.availability];
    }

    availabilityTone(employee, weekday) {
        const info = this.getAvailability(employee, weekday);
        return info?.availability || "unavailable";
    }

    async changeAvailability(employeeId, weekday, availability) {
        if (!this.canEditTeam) {
            return;
        }
        const employee = this.state.payload.employees.find((item) => item.id === employeeId);
        const current = this.getAvailability(employee, weekday);
        const values = {
            employee_id: employeeId,
            weekday: String(weekday),
            availability,
        };
        if (current?.id) {
            await this.orm.write("refuge.employee.availability", [current.id], values);
        } else {
            await this.orm.create("refuge.employee.availability", [values]);
        }
        await this.loadApp(true);
    }

    syncStaffProfileDraft() {
        const profile = this.staffProfile;
        if (!profile) {
            return;
        }
        this.state.staffProfile.draft = {
            first_name: profile.first_name || "",
            last_name: profile.last_name || "",
            email: profile.email || "",
            private_phone: profile.private_phone || "",
            preferred_start: Number(profile.preferred_start ?? 10),
            preferred_end: Number(profile.preferred_end ?? 18),
            preferred_ends_next_day: Boolean(profile.preferred_ends_next_day),
            current_password: "",
            new_password: "",
            new_password_confirm: "",
        };
        this.state.staffProfile.passwordFormOpen = false;
    }

    openPasswordForm() {
        this.state.staffProfile.passwordFormOpen = true;
        this.state.staffProfile.draft.current_password = "";
        this.state.staffProfile.draft.new_password = "";
        this.state.staffProfile.draft.new_password_confirm = "";
    }

    closePasswordForm() {
        this.state.staffProfile.passwordFormOpen = false;
        this.state.staffProfile.draft.current_password = "";
        this.state.staffProfile.draft.new_password = "";
        this.state.staffProfile.draft.new_password_confirm = "";
    }

    setStaffProfileField(field, value) {
        if (field === "preferred_ends_next_day") {
            this.state.staffProfile.draft[field] = Boolean(value);
            return;
        }
        if (field === "preferred_start" || field === "preferred_end") {
            this.state.staffProfile.draft[field] = Number(value);
            return;
        }
        this.state.staffProfile.draft[field] = value;
    }

    async saveStaffProfile() {
        if (!this.canEditStaffProfile || this.state.staffProfile.saving) {
            return;
        }
        const draft = this.state.staffProfile.draft;
        if (!draft.first_name?.trim() || !draft.last_name?.trim() || !draft.email?.trim()) {
            this.addToast("Prenom, nom et email sont obligatoires.", "info");
            return;
        }
        this.state.staffProfile.saving = true;
        try {
            await this.orm.call("refuge.app.service", "update_staff_profile", [], {
                first_name: draft.first_name.trim(),
                last_name: draft.last_name.trim(),
                email: draft.email.trim(),
                private_phone: draft.private_phone?.trim() || "",
                preferred_start: draft.preferred_start,
                preferred_end: draft.preferred_end,
                preferred_ends_next_day: draft.preferred_ends_next_day,
            });
            await this.loadApp(true);
            this.syncStaffProfileDraft();
            this.addToast("Profil enregistre.", "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "info");
        } finally {
            this.state.staffProfile.saving = false;
        }
    }

    async changeStaffPassword() {
        if (!this.canEditStaffProfile || this.state.staffProfile.passwordSaving) {
            return;
        }
        const draft = this.state.staffProfile.draft;
        if (!draft.current_password || !draft.new_password || !draft.new_password_confirm) {
            this.addToast("Remplissez tous les champs mot de passe.", "info");
            return;
        }
        if (draft.new_password !== draft.new_password_confirm) {
            this.addToast("Les nouveaux mots de passe ne correspondent pas.", "info");
            return;
        }
        this.state.staffProfile.passwordSaving = true;
        try {
            await this.orm.call("refuge.app.service", "change_staff_password", [], {
                current_password: draft.current_password,
                new_password: draft.new_password,
                new_password_confirm: draft.new_password_confirm,
            });
            this.closePasswordForm();
            this.addToast("Mot de passe modifie.", "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "info");
        } finally {
            this.state.staffProfile.passwordSaving = false;
        }
    }

    async cycleAvailability(employee, weekday) {
        if (!this.canEditTeam) {
            return;
        }
        const order = ["unavailable", "available", "on_request"];
        const current = this.getAvailability(employee, weekday);
        const currentValue = current?.availability || "unavailable";
        const nextIndex = (order.indexOf(currentValue) + 1) % order.length;
        await this.changeAvailability(employee.id, weekday, order[nextIndex]);
    }

    isOwnShift(shift) {
        return this.isEmployeeView && Number(shift.employee_id) === this.currentEmployeeId;
    }

    collectShiftBlocks() {
        const blocks = (this.state.payload.shifts || []).map((shift) => ({
            date: shift.date,
            start: Number(shift.start_hour),
            end: Number(shift.end_hour),
        }));
        const draft = this.state.modal.draft;
        if (this.state.modal.open && draft?.date) {
            blocks.push({
                date: draft.date,
                start: Number(draft.start_hour),
                end: Number(draft.end_hour),
            });
        }
        return blocks;
    }

    suggestNextShiftDraft() {
        const employee = this.plannableEmployees[0];
        if (!employee) {
            return null;
        }
        const blocks = this.collectShiftBlocks();
        const weekDays = this.planningWeekDays;
        const base = {
            employee_id: String(employee.id),
            role: employee.job_label || "Equipe",
            state: "proposed",
        };

        if (!blocks.length) {
            const day = weekDays.find((entry) => !this.isDayClosed(entry)) || weekDays[0];
            return this.normalizeShiftDraft({
                ...base,
                date: day?.date || this.state.calendarWeekStart,
                start_hour: 10,
                end_clock_hour: 17.5,
                end_ends_next_day: false,
            });
        }

        for (const day of weekDays) {
            if (this.isDayClosed(day)) {
                continue;
            }
            const dayBlocks = blocks.filter((block) => block.date === day.date);
            const start = dayBlocks.length ? Math.max(...dayBlocks.map((block) => block.end)) : 10;
            const duration = dayBlocks.length ? 1.5 : 7.5;
            const end = Math.min(start + duration, this.calendarEndHour());
            if (end - start >= 0.5 && start < this.calendarEndHour()) {
                const endsNextDay = end > 24.001;
                return this.normalizeShiftDraft({
                    ...base,
                    date: day.date,
                    start_hour: start,
                    end_clock_hour: clockHourFromSlot(end),
                    end_ends_next_day: endsNextDay,
                });
            }
        }

        const fallbackDay = weekDays[0];
        return this.normalizeShiftDraft({
            ...base,
            date: fallbackDay?.date || this.state.calendarWeekStart,
            start_hour: 10,
            end_clock_hour: 11.5,
            end_ends_next_day: false,
        });
    }

    addShift() {
        if (!this.canEditCalendar) {
            return;
        }
        const draft = this.suggestNextShiftDraft();
        if (!draft) {
            return;
        }
        this.openModal(null, draft);
    }

    get planningWeekDays() {
        if (!this.state.calendarWeekStart) {
            return [];
        }
        const monday = parseLocalDate(this.state.calendarWeekStart);
        return [0, 1, 2, 3, 4, 5, 6].map((offset) => {
            const current = new Date(monday);
            current.setDate(monday.getDate() + offset);
            return {
                weekday: offset,
                date: formatLocalDate(current),
                dayNum: current.getDate(),
                dowShort: new Intl.DateTimeFormat("fr-FR", { weekday: "narrow" }).format(current),
                label: new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "2-digit", month: "2-digit" }).format(
                    current
                ),
                longLabel: new Intl.DateTimeFormat("fr-FR", {
                    weekday: "long",
                    day: "numeric",
                    month: "long",
                }).format(current),
            };
        });
    }

    isCalendarToday(dateText) {
        return dateText === formatLocalDate(new Date());
    }

    shiftsCountForDate(date) {
        return this.shiftsForDay(date).length;
    }

    calendarPillClasses(day, index) {
        const classes = ["rfcc-mcal-day"];
        if (this.state.calendarMobileDayIndex === index) {
            classes.push("is-active");
        }
        if (this.isCalendarToday(day.date)) {
            classes.push("is-today");
        }
        if (this.isDayClosed(day)) {
            classes.push("is-closed");
        }
        return classes.join(" ");
    }

    get mobileCalendarSummary() {
        const day = this.mobileCalendarActiveDay;
        if (!day) {
            return { shifts: 0, holes: 0, closed: true };
        }
        const closed = this.isDayClosed(day);
        return {
            shifts: this.shiftsCountForDate(day.date),
            holes: closed ? 0 : this.uncoveredSlotsForDay(day).length,
            closed,
        };
    }

    get mobileCalendarTimeline() {
        const day = this.mobileCalendarActiveDay;
        if (!day || this.isDayClosed(day)) {
            return [];
        }
        const items = [];
        for (const slot of this.uncoveredSlotsForDay(day)) {
            items.push({
                kind: "hole",
                id: `hole-${slot.id}`,
                start: Number(slot.start_hour),
                slot,
            });
        }
        for (const shift of this.mobileCalendarShifts) {
            items.push({
                kind: "shift",
                id: `shift-${shift.id}`,
                start: Number(shift.start_hour),
                shift,
            });
        }
        return items.sort((a, b) => a.start - b.start || (a.kind === "hole" ? -1 : 1));
    }

    agendaShiftCardClasses(shift) {
        const classes = ["rfcc-mcal-item", "rfcc-mcal-item--shift"];
        if (this.isOwnShift(shift)) {
            classes.push("rfcc-mcal-item--mine");
        }
        const warning = this.shiftSchedulingWarning(shift);
        if (warning?.level === "unavailable") {
            classes.push("rfcc-mcal-item--alert");
        } else if (warning?.level === "preference") {
            classes.push("rfcc-mcal-item--warn");
        }
        const colorClass = this.shiftColorClass(shift).replace("rfcc-calendar__event", "rfcc-mcal-item");
        classes.push(colorClass);
        return classes.join(" ");
    }

    addShiftForMobileDay() {
        if (!this.canEditCalendar) {
            return;
        }
        const day = this.mobileCalendarActiveDay;
        if (!day || this.isDayClosed(day)) {
            return;
        }
        const holes = this.uncoveredSlotsForDay(day);
        if (holes.length) {
            this.addShiftOnSlot(day.date, holes[0]);
            return;
        }
        const dayShifts = this.shiftsForDay(day.date);
        let startHour = 10;
        if (dayShifts.length) {
            startHour = Math.max(...dayShifts.map((s) => Number(s.end_hour))) + 0.5;
        }
        const endHour = Math.min(startHour + 2, this.calendarEndHour());
        const employee = this.plannableEmployees[0];
        if (!employee) {
            return;
        }
        this.openModal(
            null,
            this.normalizeShiftDraft({
                employee_id: String(employee.id),
                role: employee.job_label || "Equipe",
                date: day.date,
                start_hour: startHour,
                end_clock_hour: clockHourFromSlot(endHour),
                end_ends_next_day: shiftEndsNextDay(endHour),
                state: "proposed",
            })
        );
    }

    get calendarDisplayDays() {
        const days = this.planningWeekDays;
        if (!this.state.isMobileViewport || !days.length) {
            return days;
        }
        const index = Math.min(
            Math.max(this.state.calendarMobileDayIndex, 0),
            days.length - 1
        );
        return [days[index]];
    }

    get calendarMobileDayLabel() {
        const days = this.planningWeekDays;
        if (!days.length) {
            return "";
        }
        const index = Math.min(
            Math.max(this.state.calendarMobileDayIndex, 0),
            days.length - 1
        );
        return days[index].longLabel || days[index].label;
    }

    get calendarUsesDayView() {
        return this.state.isMobileViewport;
    }

    get mobileCalendarActiveDay() {
        const days = this.planningWeekDays;
        if (!days.length) {
            return null;
        }
        const index = Math.min(
            Math.max(this.state.calendarMobileDayIndex, 0),
            days.length - 1
        );
        return days[index];
    }

    get mobileCalendarShifts() {
        const day = this.mobileCalendarActiveDay;
        if (!day) {
            return [];
        }
        return this.shiftsForDay(day.date)
            .slice()
            .sort(
                (a, b) =>
                    (a.start_hour - b.start_hour) ||
                    (a.end_hour - b.end_hour) ||
                    (a.id - b.id)
            );
    }

    get mobileCalendarUncoveredSlots() {
        const day = this.mobileCalendarActiveDay;
        if (!day || this.isDayClosed(day)) {
            return [];
        }
        return this.uncoveredSlotsForDay(day);
    }

    onAgendaShiftClick(shift) {
        if (this.state.isDragging || this.state.resizePreview || this.resizeSession) {
            return;
        }
        if (!this.canEditCalendar && !this.isStaffRole) {
            return;
        }
        this.openModal(shift, null, { readOnly: !this.canEditCalendar });
    }

    slotsForWeekday(weekday) {
        return (this.state.payload.opening_slots || []).filter((slot) => Number(slot.weekday) === Number(weekday));
    }

    isDayClosed(day) {
        return this.slotsForWeekday(day.weekday).length === 0;
    }

    dayHeaderClasses(day) {
        const classes = ["rfcc-calendar__day"];
        if (this.isDayClosed(day)) {
            classes.push("rfcc-calendar__day--closed");
        }
        return classes.join(" ");
    }

    dayColumnClasses(day) {
        const classes = ["rfcc-calendar__col"];
        if (this.isDayClosed(day)) {
            classes.push("rfcc-calendar__col--closed");
        }
        return classes.join(" ");
    }

    calendarColumnStyle(day) {
        return `min-height:${this.calendarColumnHeightPx()}px`;
    }

    sameShiftId(leftId, rightId) {
        return +leftId === +rightId;
    }

    isShiftResizing(shift) {
        return this.state.resizePreview && this.sameShiftId(this.state.resizePreview.shiftId, shift.id);
    }

    canDragShift(shift) {
        return this.canEditCalendar && !this.isShiftResizing(shift);
    }

    shiftsForDay(date) {
        return (this.state.payload.shifts || []).filter((shift) => shift.date === date);
    }

    dayEventsWithLane(date) {
        const events = this.shiftsForDay(date)
            .slice()
            .sort((a, b) => (a.start_hour - b.start_hour) || (a.end_hour - b.end_hour) || (a.id - b.id));
        if (!events.length) {
            return [];
        }
        const clusters = [];
        let cluster = [];
        let clusterEnd = -Infinity;
        for (const event of events) {
            if (cluster.length && event.start_hour >= clusterEnd - 0.001) {
                clusters.push(cluster);
                cluster = [];
                clusterEnd = -Infinity;
            }
            cluster.push(event);
            clusterEnd = Math.max(clusterEnd, event.end_hour);
        }
        if (cluster.length) {
            clusters.push(cluster);
        }
        const result = [];
        for (const group of clusters) {
            const laneEnds = [];
            const placed = group.map((event) => {
                let lane = laneEnds.findIndex((endHour) => endHour <= event.start_hour + 0.001);
                if (lane === -1) {
                    lane = laneEnds.length;
                    laneEnds.push(event.end_hour);
                } else {
                    laneEnds[lane] = event.end_hour;
                }
                return { event, lane };
            });
            const laneCount = laneEnds.length;
            for (const { event, lane } of placed) {
                result.push({ ...event, _lane: lane, _laneCount: laneCount });
            }
        }
        return result;
    }

    calendarEndHour() {
        let max = CALENDAR_END_HOUR_DEFAULT;
        for (const slot of this.state.payload?.opening_slots || []) {
            max = Math.max(max, Math.ceil(Number(slot.end_hour) || 0));
        }
        for (const shift of this.state.payload?.shifts || []) {
            let end = Number(shift.end_hour) || 0;
            if (this.state.resizePreview && this.sameShiftId(this.state.resizePreview.shiftId, shift.id)) {
                end = Number(this.state.resizePreview.endHour) || end;
            }
            max = Math.max(max, Math.ceil(end));
        }
        const draft = this.state.modal?.draft;
        if (this.state.modal?.open && draft?.end_hour) {
            max = Math.max(max, Math.ceil(Number(draft.end_hour)));
        }
        return max;
    }

    planningHours() {
        const hours = [];
        for (let hour = CALENDAR_START_HOUR; hour <= this.calendarEndHour(); hour += 1) {
            hours.push(hour);
        }
        return hours;
    }

    calendarColumnHeightPx() {
        return (this.calendarEndHour() - CALENDAR_START_HOUR) * CALENDAR_PX_PER_HOUR;
    }

    topPxFromHour(hour) {
        return (hour - CALENDAR_START_HOUR) * CALENDAR_PX_PER_HOUR;
    }

    hourFromPointerY(relativeY, containerHeight) {
        const totalHours = this.calendarEndHour() - CALENDAR_START_HOUR;
        const rawHour = CALENDAR_START_HOUR + (relativeY / containerHeight) * totalHours;
        return Math.round(rawHour * 2) / 2;
    }

    shiftStyle(shift) {
        const previewEnd =
            this.state.resizePreview && Number(this.state.resizePreview.shiftId) === Number(shift.id)
                ? this.state.resizePreview.endHour
                : shift.end_hour;
        const top = this.topPxFromHour(shift.start_hour);
        const height = Math.max((previewEnd - shift.start_hour) * CALENDAR_PX_PER_HOUR, 24);
        const laneCount = shift._laneCount || 1;
        const lane = shift._lane || 0;
        const gap = 3;
        const colWidth = (100 - gap * 2) / laneCount;
        const leftPercent = gap + lane * colWidth;
        return `top:${top}px;height:${height}px;left:calc(${leftPercent}%);width:calc(${colWidth}% - 2px);`;
    }

    isShiftDragging(shift) {
        return Number(this.state.dragPreview?.shiftId) === Number(shift.id);
    }

    shiftSchedulingMessage(shift) {
        return this.shiftSchedulingWarning(shift)?.message || "";
    }

    shiftEventClasses(shift) {
        const classes = ["rfcc-calendar__event"];
        if (this.isEmployeeView && !this.isOwnShift(shift)) {
            classes.push("rfcc-calendar__event--muted");
        } else {
            classes.push(this.shiftColorClass(shift));
            if (this.isOwnShift(shift)) {
                classes.push("rfcc-calendar__event--mine");
            }
        }
        const warning = this.shiftSchedulingWarning(shift);
        if (warning?.level === "unavailable") {
            classes.push("rfcc-calendar__event--unavailable");
        } else if (warning?.level === "preference") {
            classes.push("rfcc-calendar__event--warning");
        }
        if (this.isShiftDragging(shift)) {
            classes.push("rfcc-calendar__event--ghost");
        }
        return classes.join(" ");
    }

    displayedEndHour(shift) {
        if (this.state.resizePreview && Number(this.state.resizePreview.shiftId) === Number(shift.id)) {
            return this.state.resizePreview.endHour;
        }
        return shift.end_hour;
    }

    shiftColorClass(shift) {
        const colors = [
            "rfcc-calendar__event--blue",
            "rfcc-calendar__event--green",
            "rfcc-calendar__event--orange",
            "rfcc-calendar__event--purple",
            "rfcc-calendar__event--teal",
        ];
        const idx = (shift.employee_id || shift.id || 0) % colors.length;
        return colors[idx];
    }

    openingStyle(slot) {
        const top = this.topPxFromHour(slot.start_hour);
        const height = Math.max((slot.end_hour - slot.start_hour) * CALENDAR_PX_PER_HOUR, 12);
        return `top:${top}px;height:${height}px;`;
    }

    getEmployeeById(employeeId) {
        return (this.state.payload.employees || []).find((employee) => Number(employee.id) === Number(employeeId));
    }

    getPlanningDay(date) {
        return this.planningWeekDays.find((day) => day.date === date);
    }

    getAvailabilityForShift(employeeId, date) {
        const employee = this.getEmployeeById(employeeId);
        const day = this.getPlanningDay(date);
        if (!employee || !day) {
            return null;
        }
        return this.getAvailability(employee, day.weekday);
    }

    shiftSchedulingWarning(shift) {
        const day = this.getPlanningDay(shift.date);
        if (day && this.isDayClosed(day)) {
            return {
                level: "unavailable",
                message: "Jour ferme (etablissement ferme ce jour-la).",
            };
        }
        const info = this.getAvailabilityForShift(shift.employee_id, shift.date);
        if (!info || info.availability === "unavailable") {
            return {
                level: "unavailable",
                message: "Employe indisponible ce jour-la.",
            };
        }
        if (info.availability === "on_request") {
            return {
                level: "unavailable",
                message: "Disponible sur demande uniquement ce jour-la.",
            };
        }
        const prefStart = info.preferred_start;
        const prefEnd = info.preferred_end;
        if (prefStart != null && prefEnd != null) {
            if (shift.start_hour < prefStart || shift.end_hour > prefEnd) {
                return {
                    level: "preference",
                    message: `Hors horaires preferes (${this.formatHour(prefStart)} – ${this.formatHour(prefEnd)}).`,
                };
            }
        }
        return null;
    }

    modalSchedulingHint() {
        const draft = this.state.modal.draft;
        if (!draft.employee_id || !draft.date || !this.state.activeWeekId) {
            return "";
        }
        const fakeShift = {
            employee_id: Number(draft.employee_id),
            date: draft.date,
            start_hour: Number(draft.start_hour),
            end_hour: Number(draft.end_hour),
        };
        const hints = [];
        const availability = this.shiftSchedulingWarning(fakeShift);
        if (availability?.message) {
            hints.push(availability.message);
        }
        if (this._modalLegalHint) {
            hints.push(this._modalLegalHint);
        }
        return hints.join(" ");
    }

    async refreshModalLegalHint() {
        const draft = this.state.modal.draft;
        if (!draft.employee_id || !draft.date || !this.state.activeWeekId) {
            this._modalLegalHint = "";
            return;
        }
        try {
            const values = this.buildShiftValues(draft);
            const result = await this.validateShiftValues(values, this.state.modal.entryId);
            this._modalLegalHint = result?.ok ? "" : result.message;
        } catch {
            this._modalLegalHint = "";
        }
    }

    dayAvailabilityLabel(day) {
        const unavailable = this.plannableEmployees.filter((employee) => {
            const info = this.getAvailability(employee, day.weekday);
            return info?.availability === "unavailable";
        });
        if (!unavailable.length) {
            return "";
        }
        if (unavailable.length === 1) {
            return `${unavailable[0].name} indisponible`;
        }
        return `${unavailable.length} employes indisponibles`;
    }

    findOpeningSlotCovering(weekday, startHour, endHour) {
        let best = null;
        let bestOverlap = 0;
        for (const slot of this.slotsForWeekday(weekday)) {
            const overlap =
                Math.min(Number(endHour), Number(slot.end_hour)) -
                Math.max(Number(startHour), Number(slot.start_hour));
            if (overlap > bestOverlap) {
                bestOverlap = overlap;
                best = slot;
            }
        }
        return bestOverlap >= 0.5 ? best : null;
    }

    snapShiftToOpening(day, startHour, endHour) {
        const slot = this.findOpeningSlotCovering(day.weekday, startHour, endHour);
        if (slot) {
            return {
                start_hour: Number(slot.start_hour),
                end_hour: Number(slot.end_hour),
            };
        }
        return { start_hour: startHour, end_hour: endHour };
    }

    clampEndToOpeningSlot(weekday, startHour, proposedEnd) {
        const slot = this.findOpeningSlotCovering(weekday, startHour, proposedEnd);
        if (!slot) {
            return proposedEnd;
        }
        return Math.max(Number(startHour) + 0.5, Math.min(Number(proposedEnd), Number(slot.end_hour)));
    }

    isSlotCovered(date, slot) {
        return this.shiftsForDay(date).some(
            (shift) =>
                Math.abs(Number(shift.start_hour) - Number(slot.start_hour)) < 0.01 &&
                Math.abs(Number(shift.end_hour) - Number(slot.end_hour)) < 0.01
        );
    }

    uncoveredSlotsForDay(day) {
        return this.slotsForWeekday(day.weekday).filter((slot) => !this.isSlotCovered(day.date, slot));
    }

    async addShiftOnSlot(date, slot) {
        const employee =
            this.plannableEmployees.find((entry) =>
                (entry.job_label || "").toLowerCase().includes("barman")
            ) || this.plannableEmployees[0];
        if (!employee || !this.state.activeWeekId) {
            return;
        }
        this.openModal(
            null,
            this.normalizeShiftDraft({
                employee_id: String(employee.id),
                role: employee.job_label || "Equipe",
                date,
                start_hour: slot.start_hour,
                end_clock_hour: clockHourFromSlot(slot.end_hour),
                end_ends_next_day: shiftEndsNextDay(slot.end_hour),
                state: "proposed",
            })
        );
    }

    onCalendarSlotClick(ev, day) {
        if (!this.canEditCalendar || this.state.isDragging || this.skipNextColumnClick) {
            this.skipNextColumnClick = false;
            return;
        }
        if (ev.target.closest(".rfcc-calendar__event")) {
            return;
        }
        const slotContainer = ev.currentTarget.getBoundingClientRect();
        const relativeY = Math.max(0, Math.min(ev.clientY - slotContainer.top, slotContainer.height));
        const startHour = this.hourFromPointerY(relativeY, slotContainer.height);
        const endHour = Math.min(startHour + 1, this.calendarEndHour());
        const employee =
            this.plannableEmployees.find((entry) =>
                (entry.job_label || "").toLowerCase().includes("barman")
            ) || this.plannableEmployees[0];
        if (!employee) {
            return;
        }
        this.openModal(
            null,
            this.normalizeShiftDraft({
                employee_id: String(employee.id),
                role: employee.job_label || "Equipe",
                date: day.date,
                start_hour: startHour,
                end_clock_hour: clockHourFromSlot(endHour),
                end_ends_next_day: shiftEndsNextDay(endHour),
                state: "proposed",
            })
        );
    }

    onEntryDragStart(ev, shift) {
        if (!this.canEditCalendar || this.state.resizePreview || this.resizeSession) {
            ev.preventDefault();
            return;
        }
        ev.stopPropagation();
        this.state.isDragging = true;
        const duration = Math.max((shift.end_hour || 0) - (shift.start_hour || 0), 0.5);
        this.state.dragPreview = {
            shiftId: Number(shift.id),
            duration,
            date: shift.date || "",
            top: `${this.topPxFromHour(shift.start_hour)}px`,
            height: `${duration * CALENDAR_PX_PER_HOUR}px`,
        };
        ev.dataTransfer.setData("text/plain", String(shift.id));
        ev.dataTransfer.effectAllowed = "move";
        if (ev.dataTransfer.setDragImage) {
            const ghost = document.createElement("div");
            ghost.className = "rfcc-calendar__drag-ghost";
            ghost.textContent = shift.employee_name || "Creneau";
            document.body.appendChild(ghost);
            ev.dataTransfer.setDragImage(ghost, 20, 12);
            requestAnimationFrame(() => ghost.remove());
        }
    }

    onColumnDragOver(ev, day) {
        ev.preventDefault();
        ev.dataTransfer.dropEffect = "move";
        if (!this.state.dragPreview) {
            return;
        }
        this._pendingDragDay = day;
        this._pendingDragClientY = ev.clientY;
        this._pendingDragColumn = ev.currentTarget;
        if (this._dragOverRaf) {
            return;
        }
        this._dragOverRaf = requestAnimationFrame(() => {
            this._dragOverRaf = null;
            const pendingDay = this._pendingDragDay;
            const column = this._pendingDragColumn;
            if (!pendingDay || !column || !this.state.dragPreview) {
                return;
            }
            const container = column.getBoundingClientRect();
            const relativeY = Math.max(0, Math.min(this._pendingDragClientY - container.top, container.height));
            const centerHour = this.hourFromPointerY(relativeY, container.height);
            const duration = this.state.dragPreview.duration;
            let startHour = centerHour - duration / 2;
            startHour = Math.round(startHour * 2) / 2;
            startHour = Math.max(
                CALENDAR_START_HOUR,
                Math.min(startHour, this.calendarEndHour() - duration)
            );
            this.state.dragPreview.date = pendingDay.date;
            this.state.dragPreview.top = `${this.topPxFromHour(startHour)}px`;
            this.state.dragPreview.height = `${duration * CALENDAR_PX_PER_HOUR}px`;
        });
    }

    async onColumnDrop(ev, day) {
        ev.preventDefault();
        ev.stopPropagation();
        this.skipNextColumnClick = true;
        const shiftId = Number(ev.dataTransfer.getData("text/plain"));
        const shifts = this.state.payload.shifts || [];
        const shiftIndex = shifts.findIndex((entry) => Number(entry.id) === shiftId);
        const shift = shiftIndex >= 0 ? shifts[shiftIndex] : null;
        if (!shift) {
            this.state.isDragging = false;
            this.state.dragPreview = null;
            return;
        }
        const duration = Math.max(shift.end_hour - shift.start_hour, 0.5);
        let topPx = Number(String(this.state.dragPreview?.top || "").replace("px", ""));
        if (!Number.isFinite(topPx)) {
            const container = ev.currentTarget.getBoundingClientRect();
            const relativeY = Math.max(0, Math.min(ev.clientY - container.top, container.height));
            const centerHour = this.hourFromPointerY(relativeY, container.height);
            let startHour = Math.round((centerHour - duration / 2) * 2) / 2;
            startHour = Math.max(CALENDAR_START_HOUR, Math.min(startHour, this.calendarEndHour() - duration));
            topPx = this.topPxFromHour(startHour);
        }
        let startHour = CALENDAR_START_HOUR + topPx / CALENDAR_PX_PER_HOUR;
        startHour = Math.max(CALENDAR_START_HOUR, Math.min(startHour, this.calendarEndHour() - duration));
        let endHour = startHour + duration;
        const snapped = this.snapShiftToOpening(day, startHour, endHour);
        startHour = snapped.start_hour;
        endHour = snapped.end_hour;
        const nextValues = {
            date: day.date,
            start_hour: startHour,
            end_hour: endHour,
        };
        const values = this.buildShiftValues({ ...shift, ...nextValues });
        this.state.isDragging = false;
        this.state.dragPreview = null;
        if (!(await this.checkShiftLegal(values, shift.id))) {
            await this.loadApp(true);
            return;
        }
        try {
            await this.persistShift(values, shift.id);
            await this.loadApp(true);
        } catch (error) {
            this.addToast(this.extractOdooError(error), "info");
            await this.loadApp(true);
        }
    }

    onEntryDragEnd() {
        this.state.isDragging = false;
        this.state.dragPreview = null;
        this._pendingDragDay = null;
    }

    onResizeStart(ev, shift) {
        ev.preventDefault();
        ev.stopPropagation();
        if (!this.canEditCalendar || !shift?.id) {
            return;
        }
        this.suppressEntryClick = true;
        this.shiftInteracting = Number(shift.id);
        this.resizeMoved = false;
        this.resizeSession = {
            shiftId: Number(shift.id),
            startY: ev.clientY,
            startHour: Number(shift.start_hour),
            initialEndHour: Number(shift.end_hour),
            weekday: this.getPlanningDay(shift.date)?.weekday ?? 0,
        };
        this.state.resizePreview = {
            shiftId: Number(shift.id),
            endHour: Number(shift.end_hour),
        };
        window.addEventListener("pointermove", this.onResizeMoveBound);
        window.addEventListener("pointerup", this.onResizeEndBound);
        window.addEventListener("pointercancel", this.onResizeEndBound);
    }

    onResizeMove(ev) {
        if (!this.resizeSession) {
            return;
        }
        const deltaY = ev.clientY - this.resizeSession.startY;
        if (Math.abs(deltaY) > 3) {
            this.resizeMoved = true;
        }
        const deltaHours = Math.round((deltaY / CALENDAR_PX_PER_HOUR) * 2) / 2;
        let newEnd = this.resizeSession.initialEndHour + deltaHours;
        newEnd = this.clampEndToOpeningSlot(
            this.resizeSession.weekday,
            this.resizeSession.startHour,
            newEnd
        );
        newEnd = Math.max(this.resizeSession.startHour + 0.5, Math.min(newEnd, this.calendarEndHour()));
        this.state.resizePreview = {
            shiftId: this.resizeSession.shiftId,
            endHour: newEnd,
        };
    }

    async onResizeEnd() {
        window.removeEventListener("pointermove", this.onResizeMoveBound);
        window.removeEventListener("pointerup", this.onResizeEndBound);
        window.removeEventListener("pointercancel", this.onResizeEndBound);
        if (!this.resizeSession) {
            this.state.resizePreview = null;
            this.shiftInteracting = null;
            this.suppressEntryClick = false;
            return;
        }
        const shiftId = this.resizeSession.shiftId;
        const shiftIndex = (this.state.payload.shifts || []).findIndex(
            (entry) => Number(entry.id) === Number(shiftId)
        );
        const shift = shiftIndex >= 0 ? this.state.payload.shifts[shiftIndex] : null;
        const nextEnd = this.state.resizePreview?.endHour;
        const changed = shift && Number.isFinite(nextEnd) && Math.abs(Number(shift.end_hour) - Number(nextEnd)) >= 0.01;
        const moved = this.resizeMoved;
        this.resizeSession = null;
        this.state.resizePreview = null;
        const releaseInteraction = () => {
            this.shiftInteracting = null;
            if (moved) {
                this.suppressEntryClick = true;
                setTimeout(() => {
                    this.suppressEntryClick = false;
                }, 400);
            } else {
                this.suppressEntryClick = false;
            }
        };
        if (!changed) {
            releaseInteraction();
            return;
        }
        const values = this.buildShiftValues({ ...shift, end_hour: Number(nextEnd) });
        if (!(await this.checkShiftLegal(values, shiftId))) {
            await this.loadApp(true);
            releaseInteraction();
            return;
        }
        try {
            await this.persistShift(values, shiftId);
            await this.loadApp(true);
        } catch (error) {
            this.addToast(this.extractOdooError(error), "info");
            await this.loadApp(true);
        } finally {
            releaseInteraction();
        }
    }

    dragPreviewStyle() {
        if (!this.state.dragPreview) {
            return "";
        }
        return `top:${this.state.dragPreview.top};height:${this.state.dragPreview.height};`;
    }

    openModal(shift, draft, options = {}) {
        const readOnly = options.readOnly ?? false;
        const baseDraft = draft || {
            employee_id: shift?.employee_id ? String(shift.employee_id) : "",
            role: shift?.role || "",
            date: shift?.date || this.state.calendarWeekStart || "",
            start_hour: shift?.start_hour ?? 10,
            end_clock_hour: clockHourFromSlot(shift?.end_hour ?? 18),
            end_ends_next_day: shiftEndsNextDay(shift?.end_hour ?? 18),
            state: shift?.state || "proposed",
        };
        this._modalLegalHint = "";
        this.state.modal = {
            open: true,
            readOnly,
            saving: false,
            entryId: shift?.id || null,
            draft: this.normalizeShiftDraft(baseDraft),
        };
        this.refreshModalLegalHint();
    }

    onCalendarEntryClick(ev, shift) {
        if (
            this.state.isDragging ||
            this.state.resizePreview ||
            this.resizeSession ||
            this.suppressEntryClick ||
            this.shiftInteracting
        ) {
            return;
        }
        if (!this.canEditCalendar && !this.isStaffRole) {
            return;
        }
        if (ev.target.closest(".rfcc-calendar__resize")) {
            return;
        }
        ev.stopPropagation();
        this.openModal(shift, null, { readOnly: !this.canEditCalendar });
    }

    closeModal() {
        if (this.state.modal.saving) {
            return;
        }
        this.state.modal.open = false;
    }

    setModalField(field, value) {
        if (field === "start_hour" || field === "end_clock_hour") {
            this.state.modal.draft[field] = Number(value);
        } else if (field === "end_ends_next_day") {
            this.state.modal.draft[field] = Boolean(value);
        } else {
            this.state.modal.draft[field] = value;
        }
        const draft = this.state.modal.draft;
        draft.end_hour = slotHourFromClock(draft.end_clock_hour, draft.end_ends_next_day);
        this.refreshModalLegalHint();
    }

    onModalEndsNextDayChange(ev) {
        this.setModalField("end_ends_next_day", ev.target.checked);
    }

    modalEndHourHelp() {
        const draft = this.state.modal.draft;
        if (!draft?.end_ends_next_day) {
            return "Heure de fin sur le meme jour (format 24 h, ex. 18:00).";
        }
        const clock = this.formatHour(draft.end_clock_hour);
        const technical = this.formatHour(draft.end_hour);
        return `Fermeture le lendemain matin a ${clock} (valeur technique ${technical} dans le planning, comme 25 h = 01:00).`;
    }

    onModalEmployeeChange(ev) {
        this.setModalField("employee_id", ev.target.value);
    }

    onModalDateChange(ev) {
        this.setModalField("date", ev.target.value);
    }

    onModalHourChange(field, ev) {
        this.setModalField(field, ev.target.value);
    }

    async saveModal() {
        if (this.isModalReadOnly || this.state.modal.saving || !this.state.activeWeekId) {
            return;
        }
        const draft = this.state.modal.draft;
        if (!draft.employee_id || !draft.date) {
            return;
        }
        const values = this.buildShiftValues(draft);
        if (!(await this.checkShiftLegal(values, this.state.modal.entryId))) {
            return;
        }
        this.state.modal.saving = true;
        try {
            await this.persistShift(values, this.state.modal.entryId);
            this.state.modal.open = false;
            await this.loadApp(true);
            this.addToast("Creneau enregistre.", "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "info");
        } finally {
            this.state.modal.saving = false;
        }
    }

    async deleteModal() {
        if (this.isModalReadOnly || !this.state.modal.entryId || this.state.modal.saving) {
            return;
        }
        this.state.modal.saving = true;
        try {
            await this.orm.call("refuge.app.service", "delete_shift", [this.state.modal.entryId]);
            this.state.modal.open = false;
            await this.loadApp(true);
            this.addToast("Creneau supprime.", "success");
        } catch (error) {
            this.addToast(this.extractOdooError(error), "info");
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

    orderStateLabel(state) {
        return {
            pending: "En attente",
            preparing: "En préparation",
            ready: "Prête",
            done: "Terminée",
            cancelled: "Annulée",
        }[state] || state;
    }

    orderSourceLabel(source) {
        return {
            table: "Commande table",
            pos: "Caisse",
        }[source] || source;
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
        const label = `${String(hour).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;
        return value >= 24 ? `${label} (lend.)` : label;
    }
}

registry.category("actions").add("refuge_control_center", RefugeControlCenter);
