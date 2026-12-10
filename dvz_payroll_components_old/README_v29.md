# v2.9 — Native Payroll Wage Only

- Removed duplicate `dvz_basic_pkr` field from the extension model and its employee/list UI.
- The Salary Components tab contains only the editable employee-specific One2many.
- Payroll income-tax calculations read the wage from the payslip Employment Version (`version_id`) or period-appropriate employee version, with `contract_id` compatibility fallback. No separate DVZ salary value exists.
- Older standalone preview records use the native employee/version wage when employee or date changes.
- Changes apply only to `dvz_payroll_components`; `om_hr_payroll` is not modified.
- Test on a restored database and confirm that the native Payroll-tab wage and tax calculations match expected results before production deployment.
