# Validation — version 19.0.2.3.1

## Sales Order button update

Version 19.0.2.3.1 re-enables the existing Sales Order Project Costing inherited
view, using the original XML ID and existing action. It does not add a second
copy of the button. The Project and Analytic Account buttons remain available.
The SO action opens the same dashboard with its analytic account, company and
Sales Order selected. The existing accounting access groups are retained.
Targeted XML inheritance, single-button and action checks were performed for
this change. The 34 regression results below apply to the unchanged costing
backend from version 19.0.2.3.0.

## Executed checks

- **34 regression tests passed**: 20 aggregation tests and 14 backend-method
  fixture tests. Run from the addon directory with:

  ```bash
  python3 -m unittest discover -s tests -p 'test_cost*.py'
  ```

- Tested repeated analytic source IDs, separate equal-value postings, partial
  bills, signed credits/refunds, 80% allocations, several purchase orders,
  unique SO/PO quantity counting, zero and unavailable quantities, compatible
  units, unrelated unit roots, no-product expenses and repeated refreshes.
- Tested exact PO-line/analytic-line actions, one-record forms and restricted
  multi-record lists, early read-access checks and cross-project SO rejection.
- Generated and inspected Excel workbooks in tests: totals reconcile, source
  identifiers remain present, product code precedes product, requested columns
  are hidden reversibly, refunds remain negative, and formula-like descriptions
  remain literal text.
- Imported the addon against the official Odoo 19 Python runtime.
- Validated all 17 Python files and 7 XML files in this package snapshot; checked
  manifest references, Odoo XML data and list/search schemas, 8 inherited-view
  XPath applications, 215 custom field references and 54 object buttons.
- Verified unit conversion with the actual Odoo 19 implementation, including
  explicit reference-root checks required by Odoo 19's UoM model.
- Compiled the dashboard SCSS successfully; reviewed responsive grid rules,
  monetary-widget wrapping, company restrictions and existing access checks.
- Checked the packaged ZIP for integrity and a single correct addon root.

## Verification limits

A live database registry installation/upgrade was not executed. An isolated
PostgreSQL start was blocked by the execution environment's socket restrictions.
No existing database or service was used or modified.

Browser pixel rendering and live clicks were not executed because the supplied
Chromium launcher had no browser binary. XML, action domains, styling syntax and
responsive rules were checked; this is not a claim of a live UI test.

The user should run the ordinary module upgrade on a staging copy before
production rollout and verify an actual project with their existing record
rules, custom dependencies and data. The new product summary consolidates
presentation; distinct accounting source records remain in the total and in
exact-source drilldowns. It does not correct duplicate postings in the ledger.
