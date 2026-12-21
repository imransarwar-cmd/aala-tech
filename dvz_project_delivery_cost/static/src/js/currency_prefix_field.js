/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/** Display-only prefix formatting; original numeric values and totals remain unchanged. */
export class DvzCurrencyPrefixField extends Component {
    static template = "dvz_project_delivery_cost.CurrencyPrefixField";
    static props = { ...standardFieldProps };

    get currency() {
        const code = this.currencyName;
        return code === "SAR" ? "SR" : code;
    }

    get currencyName() {
        const raw = this.props.record.data.currency_id;
        if (raw && typeof raw === "object") {
            // Odoo relational values can be records or serialized references.
            const name = raw.display_name || raw.displayName || raw.name || raw.data?.name || raw.data?.display_name;
            if (typeof name === "string" && name.trim()) return name.trim();
        }
        if (Array.isArray(raw) && typeof raw[1] === "string") return raw[1].trim();
        if (typeof raw === "string" && raw.trim() && !/^\d+$/.test(raw.trim())) return raw.trim();
        // Project Costing is an explicitly SAR-formatted report. Currency can be
        // absent in list row payloads despite being present on the view.
        return "SAR";
    }

    get amount() {
        const value = this.props.record.data[this.props.name];
        if (value === false || value === null || value === undefined || value === "") return "";
        const numeric = Number(value);
        if (!Number.isFinite(numeric)) return String(value);
        const number = new Intl.NumberFormat("en-US", {
            useGrouping: true,
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        }).format(numeric);
        return `${this.currency} ${number}`;
    }
}

registry.category("fields").add("dvz_currency_prefix", {
    component: DvzCurrencyPrefixField,
    displayName: "Currency before amount",
    supportedTypes: ["monetary", "float"],
    isEmpty: () => false,
});
