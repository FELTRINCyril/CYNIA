/** @odoo-module **/

import { Order } from "@point_of_sale/app/store/models";
import { patch } from "@web/core/utils/patch";

/**
 * Commandes table avec fidelite pre-appliquee : ne pas relancer le moteur
 * pos_loyalty (_updateRewards) qui supprime/reconstruit les lignes et plante
 * si reward_product_id ou couponPointChanges manquent.
 */
patch(Order.prototype, {
    init_from_JSON(json) {
        super.init_from_JSON(...arguments);
        this.refuge_loyalty_points_spent = json.refuge_loyalty_points_spent || 0;
        this.refuge_loyalty_points_deducted = Boolean(json.refuge_loyalty_points_deducted);
        if (this.refuge_loyalty_points_spent > 0) {
            this._refugeInitTableLoyaltyState();
        }
    },

    _refugeInitTableLoyaltyState() {
        if (!this.disabledRewards) {
            this.disabledRewards = new Set();
        }
        for (const line of this.get_orderlines()) {
            if (line.is_reward_line && line.reward_id) {
                this.disabledRewards.add(line.reward_id);
            }
        }
        const rewardLine = this.get_orderlines().find((l) => l.is_reward_line && l.coupon_id);
        if (!rewardLine || !this.couponPointChanges) {
            return;
        }
        const reward = this.pos.reward_by_id[rewardLine.reward_id];
        if (!reward) {
            return;
        }
        const couponId = rewardLine.coupon_id;
        if (!this.couponPointChanges[couponId]) {
            this.couponPointChanges[couponId] = {
                points: 0,
                program_id: reward.program_id.id,
                coupon_id: couponId,
                appliedRules: [],
            };
        }
    },

    _updateRewards() {
        if (this.refuge_loyalty_points_spent > 0) {
            return;
        }
        return super._updateRewards(...arguments);
    },
});
