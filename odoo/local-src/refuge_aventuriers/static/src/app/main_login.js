/** @odoo-module **/

import "refuge_aventuriers.assets_login.bundle.xml";
import { App } from "@odoo/owl";
import { makeEnv } from "@web/env";
import { session } from "@web/session";
import { templates } from "@web/core/assets";
import { rpcService } from "@web/core/network/rpc_service";
import { userService } from "@web/core/user_service";
import { ormService } from "@web/core/orm_service";
import { whenReady } from "@odoo/owl";
import { RefugeLoginPage } from "./refuge_login";

async function startRefugeLogin() {
    odoo.info = {
        db: session.db,
        server_version: session.server_version,
        server_version_info: session.server_version_info,
        isEnterprise: session.server_version_info.slice(-1)[0] === "e",
    };

    const env = makeEnv();
    env.services.rpc = rpcService.start(env);
    env.services.user = userService.start(env, { rpc: env.services.rpc });
    env.services.orm = ormService.start(env, {
        rpc: env.services.rpc,
        user: env.services.user,
    });

    const app = new App(RefugeLoginPage, {
        name: "Refuge Login",
        env,
        templates,
        dev: env.debug,
        warnIfNoStaticProps: true,
        translateFn: (text) => text,
    });
    const target = document.getElementById("refuge-login-root");
    if (!target) {
        return;
    }
    await app.mount(target);
}

whenReady(() => {
    startRefugeLogin();
});
