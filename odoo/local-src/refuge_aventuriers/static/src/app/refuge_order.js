/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { refugeCreateOrder, refugeMenuData } from "./refuge_api";

export class RefugeMenuList extends Component {
    static template = "refuge_aventuriers.RefugeMenuList";
    static props = ["categories", "cart", "addProduct", "removeProduct"];
}

export class RefugeCartPanel extends Component {
    static template = "refuge_aventuriers.RefugeCartPanel";
    static props = [
        "cartItems",
        "total",
        "customerName",
        "customerNameReadonly",
        "note",
        "setCustomerName",
        "setNote",
        "submitting",
        "submitOrder",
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
        onSuccess: { type: Function, optional: true },
    };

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
        });
        onWillStart(() => this.loadMenu());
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

    get total() {
        return this.cartItems.reduce((sum, item) => sum + item.qty * item.price, 0);
    }

    addProduct(product) {
        this.state.cart[product.id] = (this.state.cart[product.id] || 0) + 1;
    }

    removeProduct(product) {
        const next = Math.max((this.state.cart[product.id] || 0) - 1, 0);
        if (next) {
            this.state.cart[product.id] = next;
        } else {
            delete this.state.cart[product.id];
        }
    }

    setCustomerName(value) {
        if (!this.props.customerNameReadonly) {
            this.state.customerName = value;
        }
    }

    setNote(value) {
        this.state.note = value;
    }

    async submitOrder() {
        if (!this.cartItems.length || !this.props.token) {
            return;
        }
        this.state.submitting = true;
        this.state.errorMessage = null;
        try {
            const payload = await refugeCreateOrder(
                this.props.token,
                this.cartItems.map((item) => ({ product_id: item.id, qty: item.qty })),
                this.state.note,
                this.state.customerName
            );
            this.state.successOrderName = payload.order_name;
            this.state.cart = {};
            this.props.onSuccess?.(payload.order_name);
        } catch (_error) {
            this.state.errorMessage = "La commande n'a pas pu etre envoyee.";
        } finally {
            this.state.submitting = false;
        }
    }
}
