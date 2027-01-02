/** @odoo-module **/
import { SearchModel } from "@web/search/search_model";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

// Product tags are non-stored, and a product can span many allocations.
// Route these two menu choices to stock.move rather than grouping product balances.
patch(SearchModel.prototype, {
    async load(...args) {
        const result = await super.load(...args);
        if (this.resModel !== "product.product" || !this.searchItems || this.context?.to_date) {
            return result;
        }
        const items = Object.values(this.searchItems);
        const brand = items.find(item => item.type === "groupBy" &&
            item.fieldName === "dvz_product_brand_id");
        if (!brand || !items.some(item => item.fieldName === "dvz_product_department_id")) {
            return result;
        }
        for (const [key, label, id] of [["project", _t("Project"), -88501], ["customer", _t("Customer"), -88502]]) {
            if (items.some(item => item.dvzDimension === key)) continue;
            this.searchItems[id] = {
                ...brand, id, name: "dvz_ws_" + key, description: label,
                fieldName: "dvz_alloc_" + key + "_ids", dvzDimension: key,
            };
        }
        return result;
    },

    toggleSearchItem(id, ...args) {
        const item = this.searchItems?.[id];
        if (!item?.dvzDimension) {
            return super.toggleSearchItem(id, ...args);
        }
        const services = this.env.services;
        return services.orm.call("product.product", "dvz_group_allocations",
            [this.domain, item.dvzDimension], {context: this.context})
            .then(action => services.action.doAction(action));
    },
});
