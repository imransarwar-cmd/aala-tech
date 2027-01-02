/** @odoo-module **/

import { ListController } from "@web/views/list/list_controller";
import { patch } from "@web/core/utils/patch";

patch(ListController.prototype, {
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
