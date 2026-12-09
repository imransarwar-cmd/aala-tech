# 19.0.2.4.9 — Optional Show/Hide in all costing list views

- All user-facing columns in Odoo list views now specify optional="show" or optional="hide" to enable the header menu's Show/Hide controls.
- Existing default visibility and reference sheet sequencing have been preserved. Columns previously marked optional="hide" remain initially hidden.
- Internal technical fields used for domain, currency and visibility evaluation remain permanently invisible.
- Excel export retains the five reference worksheet names, wording, order, formulas, SAR-prefix monetary formats, and existing hidden supplementary columns. In Excel, use the column header context menu > Hide/Unhide; Odoo's optional attribute does not exist in XLSX.
- Existing ORM field definitions and database values are unchanged.
