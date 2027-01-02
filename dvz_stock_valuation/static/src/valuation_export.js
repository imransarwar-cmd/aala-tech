/** @odoo-module **/

import { Component, useSubEnv } from "@odoo/owl";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { ListController } from "@web/views/list/list_controller";
import { patch } from "@web/core/utils/patch";

patch(ListController.prototype, {
    setup() {
        super.setup(...arguments);
        // Pass the active controller's export operation to its own CogMenu.
        // This is scoped to the list's child environment, not a global state.
        useSubEnv({
            dvzValuationExport: {
                available: () => Boolean(this.dvzShowValuationExport),
                run: () => this.dvzExportValuation(),
            },
        });
    },
    getStaticActionMenuItems() {
        const items = super.getStaticActionMenuItems(...arguments);
        if (!this.dvzShowValuationExport) {
            return items;
        }
        return {
            ...items,
            dvzExportValuation: {
                sequence: 15,
                icon: "fa fa-download",
                description: _t("Export Valuation"),
                callback: () => this.dvzExportValuation(),
            },
        };
    },
    get dvzShowOverview() {
        // The inventory workspace overview makes additional stock RPC calls.
        // Keep it on the operational Stock screen, not the valuation report.
        if (this.model?.root?.context?.dvz_stock_valuation_report) {
            return false;
        }
        return super.dvzShowOverview;
    },
    get dvzShowValuationExport() {
        // The dedicated valuation list inherits Stock; ordinary Stock and
        // the product catalog must not expose this additional export.
        return this.props.resModel === "product.product" &&
            this.model?.root?.context?.dvz_stock_valuation_report &&
            this.archInfo?.columns?.some(column => column.name === "dvz_stock_cost_method");
    },
    async dvzExportValuation() {
        const root = this.model.root;
        const grouping = (root.groupBy ?? root.config?.groupBy ?? this.env.searchModel?.groupBy ?? [])
            .map(group => typeof group === "string" ? group : group.fieldName ?? group.name)
            .filter(Boolean);
        const selected = (root.selection || []).map(record => record.resId).filter(Number.isInteger);
        const selectedIds = root.isDomainSelected || !selected.length ? null : selected;
        const result = await this.env.services.orm.call(
            "product.product", "dvz_export_native_stock_valuation",
            [root.domain, grouping, selectedIds],
            {context: root.context}
        );
        await this.env.services.action.doAction(result);
    },
});


// The gear menu works even when no record has been selected. The selected
// record Actions menu above uses the same controller operation and scope.
class ValuationExportMenu extends Component {
    static template = "dvz_stock_valuation.ExportMenuItem";
    static components = { DropdownItem };
    static props = {};

    async onExport() {
        const exporter = this.env.dvzValuationExport;
        if (exporter?.available()) {
            await exporter.run();
        }
    }
}

registry.category("cogMenu").add("dvz_stock_valuation.export", {
    Component: ValuationExportMenu,
    groupNumber: 10,
    isDisplayed: (env) => env.config?.viewType === "list" &&
        Boolean(env.dvzValuationExport?.available()),
}, { sequence: 15 });
