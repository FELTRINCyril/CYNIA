/** @odoo-module **/

import { jsonrpc } from "@web/core/network/rpc_service";

/**
 * Appels JSON en auth=public (ne passent pas par /web/dataset/call_kw auth=user).
 * Indispensable pour les visiteurs non connectes (utilisateur public Odoo).
 */
export function refugeApiCall(method, args = [], kwargs = {}) {
    return jsonrpc("/refuge/api/call", { method, args, kwargs });
}

export function refugeMenuData(token) {
    return jsonrpc(`/refuge/menu/data/${token}`, {});
}

export function refugeCreateOrder(
    token,
    lines,
    note,
    customerName,
    loyaltySelections = false
) {
    return jsonrpc("/refuge/order/create", {
        token,
        lines,
        note: note || false,
        customer_name: customerName || false,
        loyalty_selections: loyaltySelections || false,
    });
}

export function refugeLoyaltyOptions(lines) {
    return jsonrpc("/refuge/api/call", {
        method: "get_loyalty_options",
        args: [lines],
        kwargs: {},
    });
}
