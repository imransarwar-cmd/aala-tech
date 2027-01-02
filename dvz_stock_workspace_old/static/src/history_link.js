/** @odoo-module **/
import { Component, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

class HistoryLink extends Component {
    static props = { ...standardFieldProps };
    static template = xml`
        <button type="button" class="btn btn-link p-0 text-nowrap" t-on-click.stop="openHistory">
            <i class="fa fa-history me-1" aria-hidden="true"/>Reservations
        </button>`;
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
    }
    async openHistory() {
        const record = this.props.record;
        const action = await this.orm.call("product.product", "action_dvz_history",
            [[record.resId]], {context:record.context});
        return this.action.doAction(action);
    }
}
registry.category("fields").add("dvz_history_link", {component: HistoryLink, supportedTypes: ["char"]});
