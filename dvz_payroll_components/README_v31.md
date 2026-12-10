# Payroll Components 19.0.3.1.0 — Native BASIC

- Removed the guard that rejected native BASIC when verified payable days were zero.
- Does not edit or replace om_hr_payroll BASIC salary rules. The payslip BASIC line is calculated by om_hr_payroll.
- DVZ tax projection references the Employment Version wage without its own attendance proration.
- Attendance-based proration remains only for allowance/deduction components configured with Prorate with Payable Days.
- Other Input tax computation still uses synced attendance to determine component prorating when FBR is enabled.
- Before live use, compare calculated tax-base salary against actual BASIC salary line, particularly if om_hr_payroll BASIC has its own proration.
- Staging validation only: Python syntax and XML parsed; Odoo ORM/payroll workflow not run.
