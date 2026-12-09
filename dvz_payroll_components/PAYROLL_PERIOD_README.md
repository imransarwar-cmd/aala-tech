# 26th–25th default period (v19.0.3.10.0)

When creating a standalone employee payslip or payslip batch, the default window is the 26th of the previous month to the 25th of the selected/current month, depending on today's date.

Example on 9 Dec 2026: **26 Nov 2026 – 25 Dec 2026**.
Example on 26 Dec 2026: **26 Dec 2026 – 25 Jan 2027**.

Explicit date defaults from Odoo context or an existing batch are preserved. Previously created payslips are not modified. Users can manually edit the dates.

This feature does not reschedule payment dates, change employment structures, or control Odoo's payroll schedule. Verify the window in a staging Odoo 19 UI because installed payroll addons can override client-side period widgets.
