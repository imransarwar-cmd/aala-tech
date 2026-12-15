/** @odoo-module **/

import { useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { X2ManyField, x2ManyField } from "@web/views/fields/x2many/x2many_field";
import { ListRenderer } from "@web/views/list/list_renderer";

// A local renderer leaves the other dashboard lists and their exports untouched.
export class ExpandableSalesLines extends ListRenderer {
    static recordRowTemplate = "dvz_project_so_lines.ExpandableRow";

    setup() {
        super.setup();
        this.dvzOpen = useState({});
    }

    dvzFirstCell(record, column) {
        // Follow the user's optional column choices, even when No. is hidden.
        if (!record.data.dvz_line_info) {
            return false;
        }
        const first = this.getColumns(record).find((col) =>
            col.type === "field" && col.name !== "dvz_line_info" &&
            col.name in record.data && !this.evalInvisible(col.invisible, record)
        );
        return first?.id === column.id;
    }

    dvzExpanded(record) {
        return Boolean(this.dvzOpen[record.resId || record.id]);
    }

    dvzToggle(record) {
        const key = record.resId || record.id;
        if (this.dvzOpen[key]) {
            delete this.dvzOpen[key];
        } else {
            this.dvzOpen[key] = true;
        }
    }

    dvzLabel(record) {
        const position = record.data.dvz_line_info.position;
        return this.dvzExpanded(record)
            ? _t("Collapse sales order line %s", position)
            : _t("Expand sales order line %s", position);
    }
}

class ExpandableSalesField extends X2ManyField {
    static components = { ...X2ManyField.components, ListRenderer: ExpandableSalesLines };
}

registry.category("fields").add("dvz_expandable_so_lines", {
    ...x2ManyField,
    component: ExpandableSalesField,
    supportedTypes: ["one2many"],
});
