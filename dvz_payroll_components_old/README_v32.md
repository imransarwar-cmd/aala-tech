# Payroll Components v3.2 – salary rule Python fix

This version corrects generated `DVZ_` allowance/deduction salary rules: older Odoo payroll `inputs` does not implement dict `.get()`. Future generated rules read the actual `payslip.input_line_ids` safely and default to zero when absent. `om_hr_payroll` source is unchanged.

**Already-created salary rules will NOT be repaired just by upgrading the addon.** Run `tools/fix_generated_salary_rules.py` in an Odoo shell against a development database. It only changes rules matching the exact old faulty generated expression, and prints a list before commit. Save a DB backup first. After reviewing, `env.cr.commit()`, restart/test one draft payslip. Never run on Production without a full staged test.

Check the deductions sign relative to your payslip salary structure categories, and verify FBR tax is only applied once. This fixes the reported `EmptyLine` error, not overall payroll compliance.
