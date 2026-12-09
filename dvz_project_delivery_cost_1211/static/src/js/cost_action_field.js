/** @odoo-module **/

import { Component, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * A source link rendered as a field, so the standard list column chooser can
 * show or hide it. The server method retains ownership of the exact source
 * domain and its access checks; no record IDs are inferred in the browser.
 */
export class CostActionField extends Component {
    static template = "dvz_project_delivery_cost.CostActionField";
    static props = {
        ...standardFieldProps,
        method: String,
        label: String,
        icon: { type: String, optional: true },
        help: { type: String, optional: true },
        useRelationName: { type: Boolean, optional: true },
        showCount: { type: Boolean, optional: true },
        iconOnly: { type: Boolean, optional: true },
        valueAsTitle: { type: Boolean, optional: true },
        warning: { type: Boolean, optional: true },
    };

    setup() {
        this.action = useService("action");
        this.state = useState({ pending: false });
    }

    get fieldType() {
        return this.props.record.fields[this.props.name].type;
    }

    get value() {
        return this.props.record.data[this.props.name];
    }

    get sourceCount() {
        if (["many2many", "one2many"].includes(this.fieldType)) {
            return this.value?.count ?? this.value?.resIds?.length ?? 0;
        }
        if (this.fieldType === "many2one") {
            return this.value?.id ? 1 : 0;
        }
        if (this.fieldType === "integer") {
            return Math.max(0, this.value || 0);
        }
        return this.value ? 1 : 0;
    }

    get canOpen() {
        const resId = this.props.record.resId;
        return Number.isInteger(resId) && resId > 0 && this.sourceCount > 0;
    }

    get displayLabel() {
        if (this.props.useRelationName) {
            if (this.fieldType === "many2one") {
                return this.value?.display_name || this.props.label;
            }
            const names = (this.value?.records || [])
                .map((record) => record.data.display_name)
                .filter(Boolean);
            if (names.length) {
                const unloaded = Math.max(0, this.sourceCount - names.length);
                return names.join(", ") + (unloaded ? ` (${_t("%s more", unloaded)})` : "");
            }
        }
        return this.props.label;
    }

    get title() {
        if (this.props.valueAsTitle && typeof this.value === "string") {
            return this.value;
        }
        return [this.props.help, this.displayLabel].filter(Boolean).join(" — ");
    }

    async onClick(event) {
        event.preventDefault();
        event.stopPropagation();
        if (!this.canOpen || this.state.pending) {
            return;
        }
        const record = this.props.record;
        this.state.pending = true;
        try {
            await this.action.doActionButton({
                type: "object",
                name: this.props.method,
                resModel: record.resModel,
                resId: record.resId,
                resIds: [record.resId],
                // The action service removes some context keys in-place.
                context: { ...record.context },
            });
        } finally {
            this.state.pending = false;
        }
    }
}

export const costActionField = {
    component: CostActionField,
    displayName: _t("Cost source link"),
    supportedTypes: ["boolean", "integer", "char", "text", "many2one", "many2many", "one2many"],
    // Static metadata also supports Odoo's many2one field parser.
    relatedFields: [{ name: "display_name", type: "char" }],
    isEmpty: () => false,
    extractProps: ({ options, string, help }) => ({
        method: options.method,
        label: options.label || string || _t("Open"),
        icon: options.icon || "fa-external-link",
        help,
        useRelationName: Boolean(options.use_relation_name),
        showCount: Boolean(options.show_count),
        iconOnly: Boolean(options.icon_only),
        valueAsTitle: Boolean(options.value_as_title),
        warning: Boolean(options.warning),
    }),
};

registry.category("fields").add("dvz_cost_action", costActionField);
