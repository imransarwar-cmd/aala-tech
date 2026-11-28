# Payroll Components & FBR Tax 19.0.2.6.0

Fixes mandatory `hr.payslip.worked_days.version_id` on attendance sync. Also includes the matching version on automatically created `hr.payslip.input` lines. An invalid/missing employment version raises a user-friendly validation error instead of generating broken rows.

Tax calculation now accepts REST and ABSENT native rows as unpaid days; totals must match the payroll period. All changes are confined to `dvz_payroll_components`, and `om_hr_payroll` files remain untouched.

Test on a draft payslip in Development. Verify the selected version covers the employee and period. Configure approved FBR slabs and the salary rules in the existing payroll structure before computing. Do not confirm or post payslips during testing.

Important: Historical FBR opening inputs must be accurate and amounts must be PKR for the tax engine. Verify converted currencies and annual tax withholding manually before production deployment.
