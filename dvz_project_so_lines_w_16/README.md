# All SO Lines for Odoo 19

Version 19.0.1.1.0 works with the Product Summary layout in dvz_project_delivery_cost 19.0.2.4.13.

## Upgrade or install

1. Replace only the dvz_project_so_lines folder on the Odoo add-ons path. Leave dvz_project_delivery_cost in place.
2. Restart Odoo and upgrade **DVZ Project Costing - All SO Lines** in Apps. For a first installation, update the Apps list in developer mode, clear the Apps filter and install this companion.
3. Open **Sales → Costing → Project Costing**. Select the project and optionally one sales order. Select **Refresh Costing → All SO Lines**.
4. Choose **Export All SO Lines to Excel** on that tab to download All_SO_Lines.xlsx. The original dashboard export remains separate.

## What the tab shows

Each product or service line has a row, even without a purchase, bill or delivery. Sections, subsections, notes, blank lines and down payments are excluded. The list uses all 25 Product Summary columns in the original order, with the same 16 visible and nine optional columns. Use the column selector to display optional fields.

Select **Details** for the original sales order, line number and description. The list numbers the included rows consecutively. The source order can also contain headings and down payments, so the original line number can differ. The optional **SO Lines** link opens completed deliveries and returns for that exact row.

The Excel download reads the same selection across all pages. It keeps the 39 Product Summary worksheet columns, hidden audit fields, SAR formatting, formulas and filters. A comment on each visible Description cell identifies its original sales order, line ID and description. Refresh Costing after changes to source data or filters.

## Repeated products

- Quantities are normalized to the product unit. Each stock line uses its own completed customer deliveries less returns. When a service or manually tracked line has no transfer, it uses the delivered quantity recorded on the SO. An undelivered item shows zero.
- Each confirmed purchase contributes the selected project's share. An explicit SO line link takes priority. Shared purchase quantities, receipts and posted costs are split in proportion to the positive ordered quantities for the same product in the selection. Each signed posted cost is counted once. Credits retain their sign.
- For example, two rows ordered for 2 and 6 units receive 25% and 75% of a shared cost. A shared SAR 100 cost contributes SAR 25 and SAR 75. Deliveries stay on the actual rows.
- If there is no usable ratio because all eligible quantities are zero or units cannot be converted, the first eligible row carries the shared figures once. Remarks flags that exception.
- Used stock is shown immediately. For open orders, stock use is limited to the product's net shortage so that uneven deliveries cannot create artificial usage. Excess appears after the scoped orders are locked.
- Only costs associated with products in the selected SO lines enter this workbook. Project-wide expenses with no matching SO product remain available in the original costing views. The new report uses temporary rows and a separate download field. It creates no sale, purchase, accounting or inventory transactions.

## Verification

The offline checks run with Python, xlsxwriter and openpyxl from the companion directory.

```sh
python3 -B -m unittest discover -s tests -v
```

On staging, refresh a project with duplicate products, compare an undelivered line with its sales order, confirm that a shared cost reconciles across the repeated rows, then download the tab and check its totals.
