# Version 19.0.3.4.0 – Employee Benefits and calculation improvements

- Visible Employee Salary Components tab renamed to **Employee Benefits**. Technical `dvz_` field names, XML IDs, and generated rule codes are intentionally retained so existing database records and integrations are not broken.
- Employee Benefits table shows calculation method, configurable amount/rate, frequency, tax treatment and proration setting.
- Only basic salary is automatically prorated; benefits are not prorated unless enabled in their type settings.
- Types support fixed, percentage of full basic, percentage of prorated basic, or percentage of gross before that component.
- One-time employee-assigned taxable benefits are included in current period tax but not repeatedly projected into future months.
- Guardrails stop percentages above 100% (raise ValidationError). Existing valid values are preserved.
- Native generated salary-rule labels have human-readable names. Existing technical codes are not renamed.
- Corrected generated allowances/deductions/tax rule Python expressions to access payslip fields directly.

**Important:** No full Odoo integration environment is available in this artifact build. Install on staging and validate native BASIC/GROSS/NET results, generated rules, one-time awards and FBR withholding before production deployment. Existing reference-only probation and PF fields do not yet automatically switch wages or create deductions. The 26th–25th default period automation is not yet implemented.
