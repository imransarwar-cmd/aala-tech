# Payroll Components v2.5 — Stop zero inputs at source

- Extends `om_hr_payroll` with `get_inputs()` override to discard auto-generated default Other Inputs with amount 0.00 when employee/date changes.
- Never modifies `om_hr_payroll` source files.
- Only positive (>0) default inputs are auto-created; staff can add or edit manual negative corrections when needed.
- Does not remove existing saved payroll input rows on installed/finalized payslips.
- Default rows with 0.00 from older *draft* slips can be cleaned with Compute Sheet (existing logic). Do not apply cleanup to approved slips.
- The three legacy custom payslip pages are still addressed by `tools/disable_legacy_payslip_tabs.py` as needed from previous upgrades.

**Scope and compatibility:** This override applies to the `get_inputs(contracts, date_from, date_to)` hook in `om_hr_payroll`. Confirm that your installed fork uses this hook before upgrading. Test employee selection, changing period, manual entry, and Compute Sheet in Development before Production.
