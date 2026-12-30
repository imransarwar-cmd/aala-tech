# Payroll Components & FBR Tax — v19.0.2.3.0

Technical name: `dvz_payroll_components`. Extends `om_hr_payroll` without changing its files.

Workflow:
1. On draft payslip select employee, Date From, Date To. The addon previews actual Attendance/Annual Leave/Unpaid Rest/Unpaid Absence in the existing Worked Days table. Never defaults the full period to paid.
2. Enter positive monthly allowances and deductions in the existing Other Inputs table. Only nonzero component defaults are loaded. Other Inputs of 0 are cleaned on Compute Sheet.
3. Click the native **Compute Sheet** button. The addon reads authoritative HR attendance + validated annual leave and replaces default worked-day lines, inserts nonzero employee defaults, updates FBR tax where the salary structure contains DVZ_FBR, then invokes om_hr_payroll compute_sheet.
4. The zero-pay guard prevents a positive BASIC salary line with zero attendance/approved paid leave.

IMPORTANT: Every existing salary structure must be checked to ensure its BASIC rule prorates by verified payable days; do not deploy to Production without this end-to-end test. Partial-day leave and attendance/leave overlap block calculation for safety. Monthly source check-in records require complete check-outs. Approved annual leave is matched by name Annual/Vacation; localization names may need configuring. Unknown paid leave is blocked. For an existing saved draft, refresh employee/date fields or click Compute Sheet for source recalculation.

All code changes are within this addon, with no modifications to om_hr_payroll. Test only in development first.
