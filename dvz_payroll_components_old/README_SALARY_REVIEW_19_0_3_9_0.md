# Employee Salary Reviews (v19.0.3.9.0)

Employee > Payroll > Salary Reviews (nested tab near the top). New salary review, submit for approval, Approve/Reject only for HR Administrator/Payroll Tax Manager. Both decisions open a modal; Reject requires a reason; Go Back cancels. Rejected reviews can be returned to Draft. Existing benefits, PF, and probation fields remain.

IMPORTANT: Approving a review does NOT automatically apply effective-dated wage changes to Odoo Employment Version, and does not recalculate FBR tax. HR must process the approved revision in native employment history. This avoids corrupting wage history. Country/currency behavior remains as in v19.0.3.8.0.

No Odoo database integration tests executed. Back up and test on staging.
