/** @odoo-module **/

import { Component, onMounted, onWillStart, onWillUnmount, useEffect, useState } from "@odoo/owl";

const MOBILE_ORDER_BREAKPOINT = 1024;
import { refugeCreateOrder, refugeLoyaltyOptions, refugeMenuData } from "./refuge_api";

const FREE_DRINK_POINTS = 200;

export class RefugeMenuList extends Component {
    static template = "refuge_aventuriers.RefugeMenuList";
    static props = ["categories", "cart", "addProduct", "removeProduct"];

    setup() {
        this.state = useState({
            selectedCategoryIndex: 0,
            isMobile: false,
        });
        this._onResize = () => this._updateMobile();
        onMounted(() => {
            this._updateMobile();
            window.addEventListener("resize", this._onResize);
        });
        onWillUnmount(() => window.removeEventListener("resize", this._onResize));
    }

    _updateMobile() {
        this.state.isMobile = window.innerWidth < MOBILE_ORDER_BREAKPOINT;
    }

    get displayCategories() {
        const categories = this.props.categories || [];
        if (!this.state.isMobile || !categories.length) {
            return categories;
        }
        const index = Math.min(
            Math.max(this.state.selectedCategoryIndex, 0),
            categories.length - 1
        );
        const category = categories[index];
        return category ? [category] : [];
    }

    onCategorySelect(ev) {
        this.state.selectedCategoryIndex = Number(ev.target.value) || 0;
    }
}

export class RefugeCartPanel extends Component {
    static template = "refuge_aventuriers.RefugeCartPanel";
    static props = [
        "mobileSheet",
        "onCloseCart",
        "cartItems",
        "subtotal",
        "discountAmount",
        "freeDrinkAmount",
        "total",
        "customerName",
        "customerNameReadonly",
        "note",
        "setCustomerName",
        "setNote",
        "hasLoyalty",
        "displayLoyaltyPoints",
        "pointsSpent",
        "loyaltyLoading",
        "discountOptions",
        "selectedDiscount",
        "toggleDiscount",
        "showLoyaltyStepperForLine",
        "subFreeUnit",
        "canSubFree",
        "addFreeUnit",
        "canAddMoreFree",
        "isEligibleInCart",
        "freeLoyaltyPointsOnLine",
        "isDiscountDisabled",
        "loyaltyHint",
        "submitting",
        "submitOrder",
        "isProductFree",
        "freeUnitsForProduct",
    ];
}

export class RefugeOrderPanel extends Component {
    static template = "refuge_aventuriers.RefugeOrderPanel";
    static components = { RefugeMenuList, RefugeCartPanel };
    static props = {
        token: { type: String, optional: true },
        tableName: { type: String, optional: true },
        customerName: { type: String, optional: true },
        customerNameReadonly: { type: Boolean, optional: true },
        loyaltyPoints: { type: Number, optional: true },
        mobileOverlayOpen: { type: Boolean, optional: true },
    };

    get showMobileCart() {
        return (
            this.state.isMobile &&
            Boolean(this.props.token) &&
            !this.props.mobileOverlayOpen
        );
    }

    setup() {
        this.state = useState({
            loading: true,
            categories: [],
            cart: {},
            customerName: this.props.customerName || "",
            note: "",
            submitting: false,
            successOrderName: null,
            errorMessage: null,
            loyaltyLoading: false,
            loyaltyPoints: this.props.loyaltyPoints || 0,
            loyaltyLoaded: false,
            maxFreeDrinkPrice: 8,
            maxFreeDrinks: 0,
            discountOptions: [],
            cartEligibleDrinks: [],
            selectedDiscount: "",
            freeUnitsByProduct: {},
            cartSheetOpen: false,
            isMobile: false,
        });
        this._onResize = () => this._updateMobile();
        onMounted(() => {
            this._updateMobile();
            window.addEventListener("resize", this._onResize);
        });
        onWillUnmount(() => {
            window.removeEventListener("resize", this._onResize);
            document.body.classList.remove("rta-cart-sheet-open");
        });
        onWillStart(() => this.loadMenu());
        useEffect(
            () => {
                if (this.props.mobileOverlayOpen) {
                    this.closeCartSheet();
                }
            },
            () => [this.props.mobileOverlayOpen]
        );
    }

    _updateMobile() {
        const wasMobile = this.state.isMobile;
        this.state.isMobile = window.innerWidth < MOBILE_ORDER_BREAKPOINT;
        if (wasMobile && !this.state.isMobile) {
            this.state.cartSheetOpen = false;
        }
    }

    get cartItemCount() {
        return Object.values(this.state.cart).reduce((sum, qty) => sum + (Number(qty) || 0), 0);
    }

    openCartSheet() {
        this.state.cartSheetOpen = true;
        document.body.classList.add("rta-cart-sheet-open");
    }

    closeCartSheet() {
        this.state.cartSheetOpen = false;
        document.body.classList.remove("rta-cart-sheet-open");
    }

    async loadMenu() {
        if (!this.props.token) {
            this.state.loading = false;
            return;
        }
        this.state.errorMessage = null;
        try {
            const payload = await refugeMenuData(this.props.token);
            this.state.categories = payload.categories || [];
        } catch (_error) {
            this.state.errorMessage = "Impossible de charger le menu.";
        } finally {
            this.state.loading = false;
        }
        if (this.props.token && this.hasLoyalty) {
            await this.refreshLoyaltyOptions();
        }
    }

    get cartItems() {
        const items = [];
        for (const category of this.state.categories) {
            for (const product of category.products) {
                const qty = this.state.cart[product.id] || 0;
                if (qty) {
                    items.push({ ...product, qty });
                }
            }
        }
        return items;
    }

    get lineSpecs() {
        return this.cartItems.map((item) => ({ product_id: item.id, qty: item.qty }));
    }

    get subtotal() {
        return this.cartItems.reduce((sum, item) => sum + item.qty * item.price, 0);
    }

    get freeUnitsList() {
        const list = [];
        for (const [productId, units] of Object.entries(this.state.freeUnitsByProduct)) {
            const count = Number(units) || 0;
            for (let i = 0; i < count; i++) {
                list.push({ product_id: Number(productId), units: 1 });
            }
        }
        return list;
    }

    get pointsSpent() {
        let spent = 0;
        if (this.state.selectedDiscount === "discount_5") {
            spent += 50;
        }
        if (this.state.selectedDiscount === "discount_10") {
            spent += 100;
        }
        spent += this.freeUnitsList.length * FREE_DRINK_POINTS;
        return spent;
    }

    get pointsRemaining() {
        return Math.max((this.state.loyaltyPoints || 0) - this.pointsSpent, 0);
    }

    get freeDrinkAmount() {
        let total = 0;
        for (const item of this.cartItems) {
            const freeQty = this.freeUnitsForProduct(item.id);
            total += freeQty * item.price;
        }
        return total;
    }

    get discountAmount() {
        if (!this.state.selectedDiscount) {
            return 0;
        }
        const base = Math.max(this.subtotal - this.freeDrinkAmount, 0);
        if (this.state.selectedDiscount === "discount_10") {
            return base * 0.1;
        }
        if (this.state.selectedDiscount === "discount_5") {
            return base * 0.05;
        }
        return 0;
    }

    get total() {
        return Math.max(this.subtotal - this.freeDrinkAmount - this.discountAmount, 0);
    }

    get hasLoyalty() {
        return Boolean(this.props.loyaltyPoints || this.state.loyaltyPoints);
    }

    get displayLoyaltyPoints() {
        if (this.state.loyaltyLoaded) {
            return this.state.loyaltyPoints || 0;
        }
        return this.props.loyaltyPoints || 0;
    }

    get totalFreeUnitsSelected() {
        return Object.values(this.state.freeUnitsByProduct).reduce(
            (sum, units) => sum + (Number(units) || 0),
            0
        );
    }

    get loyaltyHint() {
        if (!this.hasLoyalty) {
            return "";
        }
        if (!this.cartItems.length) {
            return "";
        }
        if (this.state.cartEligibleDrinks.length) {
            return "";
        }
        if (this.state.maxFreeDrinks <= 0) {
            return "";
        }
        const max = this.state.maxFreeDrinkPrice;
        return `Aucune boisson éligible dans le panier. Ajoutez une boisson à ${max.toFixed(
            2
        )} € max., puis indiquez combien d'unités offrir avec les boutons − / + sous la ligne (−${FREE_DRINK_POINTS} pts par unité).`;
    }

    freeUnitsForProduct(productId) {
        return Number(this.state.freeUnitsByProduct[productId] || 0);
    }

    isProductFree(productId) {
        return this.freeUnitsForProduct(productId) > 0;
    }

    isEligibleInCart(productId) {
        return this.state.cartEligibleDrinks.some((d) => d.id === productId);
    }

    showLoyaltyStepperForLine(productId) {
        if (!this.isEligibleInCart(productId)) {
            return false;
        }
        const cur = this.freeUnitsForProduct(productId);
        if (cur > 0) {
            return true;
        }
        return this.state.maxFreeDrinks > 0;
    }

    freeLoyaltyPointsOnLine(productId) {
        return this.freeUnitsForProduct(productId) * FREE_DRINK_POINTS;
    }

    canSubFree(productId) {
        return this.freeUnitsForProduct(productId) > 0;
    }

    subFreeUnit(productId) {
        const current = this.freeUnitsForProduct(productId);
        if (current <= 0) {
            return;
        }
        if (current <= 1) {
            delete this.state.freeUnitsByProduct[productId];
        } else {
            this.state.freeUnitsByProduct[productId] = current - 1;
        }
    }

    canAddMoreFree(productId, qty) {
        const current = this.freeUnitsForProduct(productId);
        if (current >= qty) {
            return false;
        }
        return (
            this.pointsRemaining >= FREE_DRINK_POINTS &&
            this.totalFreeUnitsSelected < this.state.maxFreeDrinks
        );
    }

    isDiscountDisabled(code) {
        if (this.state.selectedDiscount && this.state.selectedDiscount !== code) {
            return true;
        }
        const cost = code === "discount_10" ? 100 : 50;
        const freeCost = this.totalFreeUnitsSelected * FREE_DRINK_POINTS;
        return freeCost + cost > this.displayLoyaltyPoints;
    }

    addProduct(product) {
        this.state.cart[product.id] = (this.state.cart[product.id] || 0) + 1;
        this.refreshLoyaltyOptions();
    }

    removeProduct(product) {
        const next = Math.max((this.state.cart[product.id] || 0) - 1, 0);
        if (next) {
            this.state.cart[product.id] = next;
        } else {
            delete this.state.cart[product.id];
            if (this.state.freeUnitsByProduct[product.id]) {
                delete this.state.freeUnitsByProduct[product.id];
            }
        }
        const maxFree = this.freeUnitsForProduct(product.id);
        if (maxFree > next) {
            this.state.freeUnitsByProduct[product.id] = next;
        }
        this.refreshLoyaltyOptions();
    }

    setCustomerName(value) {
        if (!this.props.customerNameReadonly) {
            this.state.customerName = value;
        }
    }

    setNote(value) {
        this.state.note = value;
    }

    toggleDiscount(code) {
        if (this.state.selectedDiscount === code) {
            this.state.selectedDiscount = "";
            return;
        }
        const cost = code === "discount_10" ? 100 : 50;
        const otherCost = this.freeUnitsList.length * FREE_DRINK_POINTS;
        if (cost + otherCost > this.displayLoyaltyPoints) {
            return;
        }
        this.state.selectedDiscount = code;
    }

    addFreeUnit(productId, qty) {
        const current = this.freeUnitsForProduct(productId);
        if (!this.canAddMoreFree(productId, qty)) {
            return;
        }
        this.state.freeUnitsByProduct[productId] = current + 1;
    }

    buildLoyaltySelections() {
        const free_units = [];
        for (const [productId, units] of Object.entries(this.state.freeUnitsByProduct)) {
            const count = Number(units) || 0;
            if (count > 0) {
                free_units.push({ product_id: Number(productId), units: count });
            }
        }
        return {
            discount_code: this.state.selectedDiscount || false,
            free_units,
        };
    }

    async refreshLoyaltyOptions() {
        if (!this.hasLoyalty) {
            this.state.discountOptions = [];
            this.state.cartEligibleDrinks = [];
            this.state.selectedDiscount = "";
            this.state.freeUnitsByProduct = {};
            return;
        }

        const lines = this.lineSpecs;
        this.state.loyaltyLoading = true;
        try {
            const payload = await refugeLoyaltyOptions(lines);
            this.state.loyaltyPoints = payload.points ?? this.props.loyaltyPoints ?? 0;
            this.state.loyaltyLoaded = true;
            this.state.maxFreeDrinkPrice = payload.max_free_drink_price ?? 8;
            this.state.maxFreeDrinks = payload.max_free_drinks ?? 0;
            this.state.discountOptions = payload.discount_options || [];
            this.state.cartEligibleDrinks = payload.cart_eligible_drinks || [];

            if (!lines.length) {
                this.state.selectedDiscount = "";
                this.state.freeUnitsByProduct = {};
                return;
            }

            if (
                this.state.selectedDiscount &&
                this.pointsSpent > this.displayLoyaltyPoints
            ) {
                this.state.selectedDiscount = "";
            }
            const cleaned = {};
            for (const [pid, units] of Object.entries(this.state.freeUnitsByProduct)) {
                const item = this.cartItems.find((i) => i.id === Number(pid));
                const maxUnits = item ? Math.min(Number(units), item.qty) : 0;
                if (maxUnits > 0) {
                    cleaned[pid] = maxUnits;
                }
            }
            this.state.freeUnitsByProduct = cleaned;
        } catch (_error) {
            this.state.discountOptions = [];
            this.state.cartEligibleDrinks = [];
        } finally {
            this.state.loyaltyLoading = false;
        }
    }

    async submitOrder() {
        if (!this.cartItems.length || !this.props.token) {
            return;
        }
        const selections = this.buildLoyaltySelections();
        if (selections.free_units.length && !this.state.cartEligibleDrinks.length) {
            this.state.errorMessage = this.loyaltyHint || "Ajoutez une boisson éligible au panier.";
            return;
        }
        if (this.pointsSpent > this.displayLoyaltyPoints) {
            this.state.errorMessage = "Points de fidelite insuffisants pour cette selection.";
            return;
        }
        this.state.submitting = true;
        this.state.errorMessage = null;
        try {
            const payload = await refugeCreateOrder(
                this.props.token,
                this.lineSpecs,
                this.state.note,
                this.state.customerName,
                selections
            );
            this.state.successOrderName = payload.order_name;
            this.state.cart = {};
            this.state.selectedDiscount = "";
            this.state.freeUnitsByProduct = {};
            this.closeCartSheet();
            if (payload.loyalty_points !== undefined) {
                this.state.loyaltyPoints = payload.loyalty_points;
                this.state.loyaltyLoaded = true;
            }
            this.props.onSuccess?.(payload.order_name);
        } catch (_error) {
            this.state.errorMessage = "La commande n'a pas pu etre envoyee.";
        } finally {
            this.state.submitting = false;
        }
    }
}
