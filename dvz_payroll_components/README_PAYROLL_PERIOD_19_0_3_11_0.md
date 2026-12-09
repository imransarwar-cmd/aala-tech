# Payroll period defaults — 19.0.3.11.0

Individual payslips and payslip batches now default to the inclusive period **26th of the previous month through 25th of the selected month**. For example, if today is 9 December 2026, a new payslip defaults to **26 November 2026 – 25 December 2026**. After the 25th, the new cycle starts on the 26th.

- Defaults are applied only when creating a new payslip or batch.
- Explicit `default_date_from`/`default_date_to` (or `default_date_start`/`default_date_end`) from an action, wizard, or batch take priority.
- Saved payslips and batches are not modified, and users can manually edit dates.
- Uses user's Odoo context date rather than the server's UTC date.
- For company-specific fiscal/tax calculations, separately verify FBR tax-year and employee contracts spanning the period.
- Upgrade `dvz_payroll_components` and test on staging before production.
