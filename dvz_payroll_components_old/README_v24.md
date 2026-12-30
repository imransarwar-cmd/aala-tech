# Payroll Components v2.4 — simplified payslip interface

- Keeps existing `om_hr_payroll` tabs and salary rule execution.
- Uses the standard Other Inputs One2many; hides zero-amount rows **in the UI** (does not delete data).
- Nonzero and negative adjustments remain visible (amount != 0).
- Attendance verification and automatic Compute Sheet flow from v2.3 are retained.
- Removes no existing input definitions, salary rules or previously approved payslips.
- Legacy payslip view cleanup script in `tools/disable_legacy_payslip_tabs.py` for installations where old custom tabs remain after upgrade.

## Caution
Use only on a staging database. The native Other Inputs one2many must be tested for client-side editing and imports; zero-amount input records are hidden, not deleted. This version has not been tested against your specific Odoo 19 server's full payroll workflow.
