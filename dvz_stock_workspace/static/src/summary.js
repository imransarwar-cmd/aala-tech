/** @odoo-module **/
import { Component, useState, useEffect, onWillDestroy } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { ListController } from "@web/views/list/list_controller";
import { _t } from "@web/core/l10n/translation";

class StockOverview extends Component {
    static template = "dvz_stock_workspace.Cards";
    static props = { list: Object };
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ groups: null, error: false });
        this.seq = 0;
        this.tiles = [
            {key:"products", label:_t("Products"), icon:"cubes"},
            {key:"reserved", label:_t("With reservations"), icon:"lock"},
            {key:"spare", label:_t("Positive spare"), icon:"check-circle"},
            {key:"below", label:_t("Below buffer"), icon:"arrow-down"},
            {key:"negative", label:_t("Negative spare"), icon:"exclamation-triangle"},
        ];
        onWillDestroy(() => { this.seq++; });
        useEffect(() => {
            const timer = setTimeout(() => this.refresh(), 160);
            return () => { clearTimeout(timer); this.seq++; };
        }, () => {
            const list = this.props.list;
            return [this.scope, list.count, list.records?.[0],
                list.records?.map(r => r.data?.free_qty + "/" + r.data?.inventory_reserved_qty).join(",")];
        });
    }
    get scope() {
        return JSON.stringify([this.props.list.domain, this.props.list.context]);
    }
    async refresh() {
        const seq = ++this.seq;
        const list = this.props.list;
        this.state.error = false;
        this.state.groups = null;
        const scope = this.scope;
        try {
            const groups = await this.orm.call("product.product", "dvz_stock_overview",
                [list.domain], {context:list.context});
            if (seq === this.seq && scope === this.scope) {
                this.loadedScope = scope;
                this.state.groups = groups;
            }
        } catch (error) {
            if (seq === this.seq) {
                this.state.error = true;
                console.error("Stock overview", error);
            }
        }
    }
    count(key) {
        const groups = this.state.groups;
        return groups ? groups[key].length.toLocaleString() : "—";
    }
    width(key) {
        const groups = this.state.groups;
        return "width:" + (groups?.products.length ? 100 * groups[key].length / groups.products.length : 0) + "%";
    }
    async open(key) {
        if (!this.state.groups || this.loadedScope !== this.scope) return;
        const history = key === "history";
        const ids = history ? this.state.groups.products : this.state.groups[key];
        const result = await this.orm.call("product.product",
            history ? "action_dvz_history" : "action_dvz_snapshot",
            history ? [ids] : [ids, key], {context:this.props.list.context});
        await this.action.doAction(result);
    }
}

patch(ListController.prototype, {
    get dvzOverviewComponent() {
        return StockOverview;
    },
    get dvzShowOverview() {
        return this.props.resModel === "product.product" && this.model.root &&
            !this.model.root.context?.to_date &&
            !this.model.root.context?.dvz_workspace_snapshot &&
            this.archInfo?.columns?.some(c => c.name === "dvz_buffer_qty");
    },
});
