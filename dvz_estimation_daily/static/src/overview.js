/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const model = "dvz.estimation.rfq";
class Overview extends Component {
    static template = "dvz_estimation_daily.Overview";
    static props = ["*"];
    setup() {
        this.orm = useService("orm");
        this.actions = useService("action");
        this.data = useState({cards: [], teams: [], rows: []});
        onWillStart(() => this.reload());
    }
    async reload() {
        const result = await this.orm.call(model, "overview", []);
        const rows = await this.orm.searchRead(model, result.cards[0].domain,
            ["name","project_name","partner_id","owner_id","stage","due_date","forecast","last_day"],
            {limit:15, order:"due_date ASC, id ASC"});
        Object.assign(this.data, result, {rows});
    }
    navigate(action) {
        return this.actions.doAction(action);
    }
    newRFQ() {
        return this.actions.doAction({
            type: "ir.actions.act_window", name: "New RFQ", res_model: model,
            views: [[false, "form"]], target: "new",
        }, {onClose: () => this.reload()});
    }
    open(item) {
        return this.actions.doAction({type:"ir.actions.act_window",name:item.label,
            res_model:model,domain:item.domain,views:[[false,"list"],[false,"form"]]});
    }
    detail(row) {
        return this.actions.doAction({type:"ir.actions.act_window",name:row.name,
            res_model:model,res_id:row.id,views:[[false,"form"]]});
    }
}
registry.category("actions").add("dvz_estimation_daily.overview", Overview);
