/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/** Read-only project-cost display. Never changes the company's currency settings. */
export class DvzCurrencyPrefixField extends Component {
    static template = "dvz_project_delivery_cost.CurrencyPrefixField";
    static props = { ...standardFieldProps };

    get currency() {
        const raw = this.props.record.data.currency_id;
        // Odoo 19 many2one relational values expose display_name.
        if (raw && typeof raw === "object") {
            return raw.display_name || raw.name || "";
        }
        return "";
    }

    get amount() {
        const value = this.props.record.data[this.props.name];
        if (value === false || value === null || value === undefined || value === "") {
            return "";
        }
        const numeric = Number(value);
        if (!Number.isFinite(numeric)) return String(value);
        const number = new Intl.NumberFormat(undefined, {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        }).format(numeric);
        // If currency_id is not on this view, display the number without inventing a currency.
        return this.currency ? `${this.currency} ${number}` : number;
    }
}

registry.category("fields").add("dvz_currency_prefix", {
    component: DvzCurrencyPrefixField,
    displayName: "Currency before amount",
    supportedTypes: ["monetary", "float"],
    isEmpty: () => false,
});
