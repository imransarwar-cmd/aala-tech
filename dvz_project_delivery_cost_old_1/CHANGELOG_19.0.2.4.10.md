# 19.0.2.4.10 — SAR prefix in values

- Fix custom Odoo amount widget so numeric list cells render `SAR 5,550,404.00` with a grouping comma and two decimal places even when Odoo omits the many2one currency label from row data.
- Recognize Odoo relational `displayName` as well as `display_name`.
- Apply the same formatter to delivery-cost list and form amount fields.
- Preserve numeric types, existing calculations, Excel formulas, and optional list columns.
- No automatic currency conversion; use SAR projects only for SAR reports.
