/** @odoo-module **/

import { App, Component, onWillStart, useState, whenReady } from "@odoo/owl";
import { templates } from "@web/core/assets";
import { jsonrpc } from "@web/core/network/rpc_service";

class RefugeMenuList extends Component {
    static template = "refuge_aventuriers.RefugeMenuList";
    static props = ["categories", "cart", "addProduct", "removeProduct"];
}

class RefugeCartPanel extends Component {
    static template = "refuge_aventuriers.RefugeCartPanel";
    static props = [
        "cartItems",
        "total",
        "customerName",
        "note",
        "setCustomerName",
        "setNote",
        "submitting",
        "submitOrder",
    ];
}

class RefugeTableApp extends Component {
    static template = "refuge_aventuriers.RefugeTableApp";
    static props = ["token", "tableName"];
    static components = {
        RefugeMenuList,
        RefugeCartPanel,
    };

    setup() {
        this.state = useState({
            loading: true,
            categories: [],
            cart: {},
            customerName: "",
            note: "",
            submitting: false,
            successOrderName: null,
            errorMessage: null,
        });
        onWillStart(() => this.loadMenu());
    }

    async loadMenu() {
        this.state.errorMessage = null;
        try {
            const payload = await jsonrpc(`/refuge/menu/data/${this.props.token}`, {});
            this.state.categories = payload.categories || [];
        } catch (_error) {
            this.state.errorMessage =
                "Impossible de charger le menu. Verifiez votre connexion et reessayez.";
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
        this.state.customerName = value;
    }

    setNote(value) {
        this.state.note = value;
    }

    async submitOrder() {
        if (!this.cartItems.length) {
            return;
        }
        this.state.submitting = true;
        this.state.errorMessage = null;
        try {
            const payload = await jsonrpc("/refuge/order/create", {
                token: this.props.token,
                customer_name: this.state.customerName,
                note: this.state.note,
                lines: this.cartItems.map((item) => ({ product_id: item.id, qty: item.qty })),
            });
            this.state.successOrderName = payload.order_name;
            this.state.cart = {};
        } catch (_error) {
            this.state.errorMessage =
                "La commande n'a pas pu etre envoyee. Verifiez votre connexion puis recommencez.";
        } finally {
            this.state.submitting = false;
        }
    }
}

whenReady(() => {
    const target = document.getElementById("refuge-table-app");
    if (!target) {
        return;
    }
    const app = new App(RefugeTableApp, {
        templates,
        dev: Boolean(odoo.debug),
        props: {
            token: target.dataset.token,
            tableName: target.dataset.tableName,
        },
        translateFn: (text) => text,
    });
    app.mount(target);
});
