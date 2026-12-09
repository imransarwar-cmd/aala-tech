# Employee Benefits 19.0.2.1.0

- Native **Employee Benefits** contract fields remain in place and retain original values.
- Nine recurring allowances: fixed amount or percentage of full/prorated basic, every payroll or once, optional proration OFF by default.
- Basic salary is automatically adjusted in BASIC category using reviewed calendar payable days or the optional override. If neither is available, the period is fully payable rather than silently treating weekdays as calendar days.
- Manual cash inputs remain per-payslip and do not recur.
- Existing Odoo internal technical XML IDs/codes intentionally preserved.
- One-time allowance uses previous non-draft/non-cancel payslip lines for same employment version; test refund/reissue and historical recalculations on staging.
- Nine native allowances now have a Taxable checkbox, default ON, read by the paired payroll FBR preview. Legal exemptions need approval; the checkbox does not itself change salary-rule categories.
- Employee PF remains based on configured full wage or custom base unless configured otherwise; PF is not automatically prorated.
- Test native BASIC sequence and adjustment versus GROSS/NET sequence on an actual Odoo 19 database before production.
