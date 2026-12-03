# DVZ Project Delivery Costing

Version **19.0.2.3.1** — Odoo 19

## Project dashboard

Open the Project form, or its Analytic Account form, and use **Project Costing**.
The dashboard presents contract value, included posted cost, value less cost,
margin, direct/indirect cost, invoiced amount and outstanding customer balance.
Quick links open delivery costing, analytic transactions, orders and invoices.
Delivery Costing, Analytic Transactions and Project Costing are available on
the Project and Analytic Account forms. Project Costing is also available as
a smart button on the Sales Order form, opening the same dashboard with that
SO selected and SO Products Only enabled. Direct project access opens the
project-wide view. Existing costing menus are retained.
An analytic account must be linked to the Project; each user sees only the
records permitted by their existing access rights and allowed companies.

The default **Product Summary** has one row per product. No-product expenses
are grouped by expense account and compatible unit of measure. **Cost
Transactions** retains each original included analytic entry for inspection.
A product appearing on multiple bills or analytic entries therefore appears
once in the summary, with all its source entries still available.

## Exact source links

| Link | Records opened |
| --- | --- |
| PO / full PO | The complete linked Purchase Order(s) |
| PO Line / PO Lines | Only the original purchase line IDs linked to the included transactions |
| Analytic Line / Analytic Lines | Only the original analytic entry IDs included in the row |
| Journal Item | The exact posted account.move.line |
| Bill / Journal | The complete linked bill or journal entry |
| Sources (magnifying glass) | The report transactions contributing to the product |
| Delivery Lines (truck) | Completed outbound customer moves for that product within the selected project/SO scope |

A single exact source opens as a form. Several sources open as a list restricted
to those IDs. Source actions use read-only UI context and ordinary record access.
Missing exact links are not replaced by a guessed match on product or PO name.

## Columns and quantities

Both summary and transaction tables have a **No.** column. Product Code is
immediately before the plain Product name. **Date**, **Description**, **Product
Description** (where available), and **Product Code** start hidden; enable them
through Odoo's column selector. Existing browser column preferences may override
new defaults until the user resets or changes the column selection.

SO delivered quantities are read from unique SO lines. PO ordered/received
quantities are counted once per original matched PO line in the product summary.
Partial bills and repeated analytic entries do not multiply these context
quantities. Only POs linked to included accounting sources are represented.
The transaction table can repeat SO/PO quantities as context; do not total those
reference quantities across transaction rows.

Product-summary quantities use the product's unit of measure. Source detail
includes separate SO, PO and accounting UoMs. Incompatible or missing conversion
bases leave the relevant aggregate quantity/rate blank and show a warning link;
the signed accounting amount is retained. Zero accounting quantity does not
produce a misleading displayed unit cost. Odoo 19 reference-unit trees are
checked explicitly before conversions.

## Accounting basis

Posted expense-account analytic allocations remain authoritative. The report
uses their signed company-currency amounts, including credits and refunds.
Each analytic source ID is counted once. Distinct analytic IDs remain distinct
accounting sources; product consolidation is not deletion of duplicate postings.
If the accounting ledger itself contains an erroneous duplicate, inspect its
exact Analytic Line / Journal Item before any separate accounting correction.

**Allocated Unit Cost = allocated posted cost / accounting quantity.**
This is not a supplier quotation price or the cost of SO delivered quantity.
The separate Delivery Costing feature retains its existing delivered sales-value
basis (SO unit price multiplied by completed delivery quantity).

The selected SO limits delivery quantities. **SO Products Only** optionally limits
cost rows to that SO's products. Contract value and customer invoices remain
project-wide; the dashboard identifies an active product filter. Project value
is confirmed SO value, not recognized revenue. Invoiced values exclude VAT;
outstanding customer balances include VAT. Posted cost follows ledger treatment.

## Excel

Export Excel refreshes the report and creates **Product Summary**, **Cost
Details**, **Summary**, and **Customer Invoices** sheets. It includes numbered
rows, code before product, source IDs, signed totals and quantity notes. Hidden
date/description/code columns can be unhidden in Excel. Formula-like source text
is written as text. The workbook totals reconcile with the report snapshots.

## Upgrade the existing addon

1. Back up the database and the installed addon folder.
2. Replace the existing `dvz_project_delivery_cost` folder with the folder from
   this ZIP. Keep the same technical module name and addon path.
3. Ensure the existing `dvz_project_purchase_report` dependency and standard
   Odoo Project, Purchase, Accounting and Sales/Stock modules are available.
4. Restart Odoo and upgrade **DVZ Project Delivery Costing** from Apps, or run:

   ```bash
   python3 odoo-bin -c /path/to/odoo.conf -d YOUR_DATABASE \
     -u dvz_project_delivery_cost --stop-after-init --no-http
   ```

5. Restart normally, reload the web client to load the new stylesheet, open a
   Project or its Analytic Account, and click **Project Costing** → **Refresh
   Costing**. Adjust optional columns if this browser remembers older settings.

Upgrade the module; do not uninstall it to apply this update. Existing posted
accounting, PO lines, delivery records and costing configuration are not deleted
by this report/dashboard change. The ordinary upgrade creates the new report
model and loads views/assets. No special accounting cleanup or migration script
is required for an installation already named `dvz_project_delivery_cost`.
The historical rename procedure is retained separately in LEGACY_RENAME_GUIDE.md.

## Dependencies

`base_setup`, `project`, `sale_stock`, `analytic`, `account`, `purchase`,
`dvz_project_purchase_report`; Python package `xlsxwriter`.

## Validation

See VALIDATION.md for executed checks and limitations. A live installation
against the user's database and browser interaction remain deployment checks.
