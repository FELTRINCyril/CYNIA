/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { SelectionPopup } from "@point_of_sale/app/utils/input_popups/selection_popup";
import { ErrorPopup } from "@point_of_sale/app/errors/popups/error_popup";
import { useService } from "@web/core/utils/hooks";
import { Component } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/store/pos_hook";
import { Order } from "@point_of_sale/app/store/models";

const REWARD_PRODUCT_CODE = "REFUGE_LOYALTY_REWARD";

function getRewardProduct(pos) {
    return Object.values(pos.db.product_by_id).find((product) => product.default_code === REWARD_PRODUCT_CODE);
}

export class RefugeLoyaltyButton extends Component {
    static template = "refuge_aventuriers.RefugeLoyaltyButton";

    setup() {
        this.pos = usePos();
        this.popup = useService("popup");
    }

    get currentOrder() {
        return this.pos.get_order();
    }

    get partner() {
        return this.currentOrder?.get_partner();
    }

    get snapshot() {
        return this.currentOrder?.get_refuge_loyalty_snapshot() || {};
    }

    async click() {
        if (!this.partner) {
            await this.popup.add(ErrorPopup, {
                title: _t("Client requis"),
                body: _t("Selectionnez un client pour utiliser la fidelite."),
            });
            return;
        }
        if (!this.snapshot.baseTotal) {
            await this.popup.add(ErrorPopup, {
                title: _t("Panier vide"),
                body: _t("Ajoutez au moins un article avant d'appliquer une recompense."),
            });
            return;
        }
        const rewardProduct = getRewardProduct(this.pos);
        if (!rewardProduct) {
            await this.popup.add(ErrorPopup, {
                title: _t("Produit manquant"),
                body: _t("Le produit technique de fidelite n'est pas charge dans le POS."),
            });
            return;
        }
        const list = this.buildRewardList();
        if (!list.length) {
            await this.popup.add(ErrorPopup, {
                title: _t("Aucune recompense"),
                body: _t("Ce client n'a pas encore atteint de palier de fidelite."),
            });
            return;
        }
        const { confirmed, payload } = await this.popup.add(SelectionPopup, {
            title: _t("Choisir la recompense"),
            list,
        });
        if (!confirmed || !payload) {
            return;
        }
        this.currentOrder.clearRefugeLoyaltyReward();
        if (payload.code === "remove") {
            return;
        }
        await this.currentOrder.add_product(rewardProduct, {
            price: -payload.amount,
            merge: false,
            extras: { price_type: "manual" },
        });
        this.currentOrder.refuge_loyalty_reward_code = payload.code;
        this.currentOrder.refuge_loyalty_points_spent = payload.points;
        this.currentOrder.refuge_loyalty_reward_amount = payload.amount;
    }

    buildRewardList() {
        const snapshot = this.snapshot;
        const list = [];
        if (snapshot.currentRewardAmount) {
            list.push({
                id: "remove",
                label: _t("Retirer la recompense active"),
                item: { code: "remove" },
            });
        }
        if (snapshot.availablePoints >= 50) {
            list.push({
                id: "discount_5",
                label: `50 pts - Remise 5 % (${snapshot.discount5.toFixed(2)} EUR)`,
                item: { code: "discount_5", points: 50, amount: snapshot.discount5 },
            });
        }
        if (snapshot.availablePoints >= 100) {
            list.push({
                id: "discount_10",
                label: `100 pts - Remise 10 % (${snapshot.discount10.toFixed(2)} EUR)`,
                item: { code: "discount_10", points: 100, amount: snapshot.discount10 },
            });
        }
        if (snapshot.availablePoints >= 200) {
            list.push({
                id: "free_drink",
                label: `200 pts - Boisson offerte (${snapshot.freeDrink.toFixed(2)} EUR max)`,
                item: { code: "free_drink", points: 200, amount: snapshot.freeDrink },
            });
        }
        return list.filter((entry) => !entry.item.amount || entry.item.amount > 0);
    }
}

ProductScreen.addControlButton({
    component: RefugeLoyaltyButton,
    position: ["after", "CustomerButton"],
    condition: function () {
        return Boolean(this.pos.get_order());
    },
});

patch(Order.prototype, {
    setup() {
        super.setup(...arguments);
        this.refuge_loyalty_reward_code ||= null;
        this.refuge_loyalty_points_spent ||= 0;
        this.refuge_loyalty_reward_amount ||= 0;
    },
    init_from_JSON(json) {
        super.init_from_JSON(...arguments);
        this.refuge_loyalty_reward_code = json.refuge_loyalty_reward_code || null;
        this.refuge_loyalty_points_spent = json.refuge_loyalty_points_spent || 0;
        this.refuge_loyalty_reward_amount = json.refuge_loyalty_reward_amount || 0;
    },
    export_as_JSON() {
        const json = super.export_as_JSON(...arguments);
        json.refuge_loyalty_reward_code = this.refuge_loyalty_reward_code;
        json.refuge_loyalty_points_spent = this.refuge_loyalty_points_spent || 0;
        json.refuge_loyalty_reward_amount = this.getRefugeRewardAmount();
        return json;
    },
    export_for_printing() {
        const data = super.export_for_printing(...arguments);
        return {
            ...data,
            refuge_loyalty: this.get_refuge_loyalty_snapshot(),
        };
    },
    removeOrderline(line) {
        const removedReward = line?.product?.default_code === REWARD_PRODUCT_CODE;
        const result = super.removeOrderline(...arguments);
        if (removedReward) {
            this.clearRefugeLoyaltyReward();
        }
        return result;
    },
    clearRefugeLoyaltyReward() {
        const rewardLines = this
            .get_orderlines()
            .filter((line) => line.product.default_code === REWARD_PRODUCT_CODE);
        for (const line of rewardLines) {
            super.removeOrderline(line);
        }
        this.refuge_loyalty_reward_code = null;
        this.refuge_loyalty_points_spent = 0;
        this.refuge_loyalty_reward_amount = 0;
    },
    getRefugeRewardAmount() {
        return this
            .get_orderlines()
            .filter((line) => line.product.default_code === REWARD_PRODUCT_CODE)
            .reduce((sum, line) => sum + Math.abs(line.get_price_with_tax()), 0);
    },
    get_refuge_loyalty_snapshot() {
        const partner = this.get_partner();
        const availablePoints = partner?.refuge_loyalty_points || 0;
        const baseTotal = this
            .get_orderlines()
            .filter((line) => line.product.default_code !== REWARD_PRODUCT_CODE && line.get_price_with_tax() > 0)
            .reduce((sum, line) => sum + line.get_price_with_tax(), 0);
        const currentRewardAmount = this.getRefugeRewardAmount();
        const spentPoints = this.refuge_loyalty_points_spent || 0;
        const earnedPoints = Math.floor(Math.max(baseTotal - currentRewardAmount, 0));
        return {
            availablePoints,
            spentPoints,
            earnedPoints,
            projectedBalance: availablePoints - spentPoints + earnedPoints,
            baseTotal,
            currentRewardAmount,
            currentRewardCode: this.refuge_loyalty_reward_code,
            discount5: Number((baseTotal * 0.05).toFixed(2)),
            discount10: Number((baseTotal * 0.1).toFixed(2)),
            freeDrink: Number(Math.min(8, baseTotal).toFixed(2)),
        };
    },
});
