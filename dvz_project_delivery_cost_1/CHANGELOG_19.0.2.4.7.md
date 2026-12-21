# 19.0.2.4.7 — Match Project Costing reference workbook

- Product Summary Excel export now has the exact 39 headers (including blanks, original spelling, whitespace, multiline titles and order) found in `Project_Costing 12.07.26 (1).xlsx`.
- Restored the SALE MODULE and PURCHASE MODULE merged title bands; data headings occupy Excel row 2 and records start at row 3.
- Added formula-based SO balance, purchase balance, order shortfall, allocated stock balance and reference cost calculations to the Product Summary Excel export.
- Cost Details headings match the reference workbook; optional Receipt Amount is preserved as a hidden extension column to avoid losing an existing feature.
- Other Expenses, Summary and Customer Invoices remain in their existing positions; business/accounting source calculations remain unchanged.
- Adjusted the Product Summary Odoo list sequence and display names to match the supplied workbook for columns representable in an Odoo list. Odoo list views do not support merged spreadsheet header bands.
- Added readonly computed SO order and balance columns to the project product lines without modifying project posted costs, purchase allocations or transactions.
- Preserved Odoo 19 model design, existing action names, links, and access rights.
- Updated local export tests to validate grouped headings, 39 columns, reference formulas, and accounting totals; 33 tests pass.

Important: The source workbook has cached quantity/cost values (no native Excel formulas in the inspected reference region). The reference arithmetic has been implemented as spreadsheet formulas in the export. Amount comparisons use quantities x accounting Unit Cost and are NOT posted accounting values. Source SO order quantities use all confirmed project SOs or the selected delivery SO scope.
