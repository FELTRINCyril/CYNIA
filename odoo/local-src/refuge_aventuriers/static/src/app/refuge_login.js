/** @odoo-module **/

import { Component, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { refugeApiCall } from "./refuge_api";

export class RefugeLoginPage extends Component {
    static template = "refuge_aventuriers.RefugeLoginPage";
    static props = {};

    setup() {
        this.rpc = useService("rpc");
        this.state = useState({
            panel: "login",
            email: "",
            password: "",
            name: "",
            phone: "",
            submitting: false,
            error: "",
        });
    }

    setField(field, value) {
        this.state[field] = value;
        this.state.error = "";
    }

    setPanel(panel) {
        this.state.panel = panel;
        this.state.error = "";
    }

    async login() {
        const { email, password } = this.state;
        if (!email.trim() || !password) {
            this.state.error = "Email et mot de passe requis.";
            return;
        }
        this.state.submitting = true;
        this.state.error = "";
        try {
            await this.rpc("/web/session/authenticate", {
                db: session.db,
                login: email.trim(),
                password,
            });
            const params = new URLSearchParams(window.location.search);
            const redirect = params.get("redirect");
            window.location.href = redirect || "/refuge/app";
        } catch (_error) {
            this.state.error = "Identifiants incorrects.";
        } finally {
            this.state.submitting = false;
        }
    }

    async register() {
        const { name, email, password, phone } = this.state;
        if (!name.trim() || !email.trim() || !password) {
            this.state.error = "Nom, email et mot de passe sont obligatoires.";
            return;
        }
        this.state.submitting = true;
        this.state.error = "";
        try {
            await refugeApiCall("register_client", [name.trim(), email.trim(), password, phone]);
            await this.rpc("/web/session/authenticate", {
                db: session.db,
                login: email.trim(),
                password,
            });
            const params = new URLSearchParams(window.location.search);
            const redirect = params.get("redirect");
            window.location.href = redirect || "/refuge/app";
        } catch (error) {
            this.state.error = error?.data?.message || "Inscription impossible.";
        } finally {
            this.state.submitting = false;
        }
    }

    onSubmit(ev) {
        ev.preventDefault();
        if (this.state.panel === "login") {
            this.login();
        } else {
            this.register();
        }
    }
}
