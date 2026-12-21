# DVZ Project Delivery Costing

Version **19.0.2.3.5** — Odoo 19

## Project dashboard

Open the Project form, or its Analytic Account form, and use **Project Costing**.
The dashboard presents contract value, included posted cost, value less cost,
margin, direct/indirect cost, invoiced amount and outstanding customer balance.
Quick links open delivery costing, analytic transactions, orders, invoices and
other expenses.
Every shortcut shows a count: Delivery Costing, Analytic Transactions, Sales
Orders, Purchase Orders, Vendor Bills, Customer Invoices and Other Expenses.
The count is the number of unique documents/records that the corresponding
button opens. Other Expenses counts analytic cost entries, not bills. Several
product rows from one PO count as one purchase order; refunds count as separate
bill/invoice documents when they are included in that button's action.
Delivery Costing, Analytic Transactions and Project Costing are available on
the Project and Analytic Account forms. Project Costing is also available as
a smart button on the Sales Order form, opening the same dashboard with that
SO selected for delivery quantities. All posted project expenses are included
from either entry point. Existing costing menus are retained.
An analytic account must be linked to the Project; each user sees only the
records permitted by their existing access rights and allowed companies.

The default **Product Summary** has one row per product. No-product expenses
are grouped by expense account and compatible unit of measure. **Cost
Transactions** retains each original included analytic entry for inspection.
A product appearing on multiple bills or analytic entries therefore appears
once in the summary, with all its source entries still available.

## Services and other project expenses

The report includes every eligible posted expense allocation for the selected
analytic account and company, even when its product is missing from the Sales
Order. Service costs, supplier expenses, posted employee expenses and expense
journal entries enter through their posted accounting/analytic records. They do
not require a stock delivery or a PO link. A service line's selling price is not
treated as its actual cost; an unbilled service without a posted expense does
not create a cost row.

**Other Expenses** opens a compact list of the following included cost entries:

| Expense type | Included in this subset when |
| --- | --- |
| Service | The posted expense has a service product, including one listed on an SO or linked to a PO |
| No product | The posted expense has no product, such as an expense journal allocation |
| Outside project SO products | Its product is absent from all confirmed SOs linked to the project analytic account |

The button displays the entry count and signed subtotal. This subtotal is
already included in **Total Posted Cost**, **Direct Cost** or **Indirect Cost**;
it is not added again. Refunds and credits reduce it. The expense list retains
exact Analytic Line, Journal Item, bill and PO source links, where available.
Date, Description and Product Code remain optional hidden columns.

Classification uses the full set of confirmed project Sales Orders, so changing
the SO filter does not move expenses between categories or change the project's
posted cost. The SO filter controls delivery quantities only. The former **SO
Products Only** checkbox is removed from the dashboard; its legacy field is
retained for compatibility but no longer excludes accounting allocations,
including when an existing report still has the field enabled.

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

The list links are now individually selectable through Odoo's ordinary column
selector. A small addon-specific field widget calls the existing exact-source
actions; it does not modify the global list renderer. **PO Lines**, **Full PO**
and **Delivery Lines** start visible. **Analytic Lines**, **Sources** (the zoom
icon), **Entries**, **Bills / Journals** and **Journal Item** start hidden.
The source forms retain their source buttons and identifiers.

## Columns and quantities

Both summary and transaction tables have a **No.** column. Product Code is
immediately before the plain Product name. **Date**, **Description**, **Product
Description** (where available), and **Product Code** start hidden; enable them
through Odoo's column selector. Existing browser column preferences may override
new defaults until the user resets or changes the column selection.

SO delivered quantities are read from unique SO lines. **Project PO Qty** is
full ordered quantity multiplied by this project's current allocation percentage
on the original PO line. **Allocated Received Qty** uses the same percentage
on that line's received quantity. For example, 20 units with an 80% project
allocation show **16 units**; the remaining 4 units are excluded from this
project's quantity. A partial 80% distribution is not normalized to 100%.
An empty distribution or no matching project contributes zero project quantity.

Each unique PO line is counted once in Product Summary. **Full PO Qty** and
**Full Received Qty** remain optional columns. Cost Transactions also offers
**Project Allocation %**, and the exact PO Line button opens its source.
For several POs, each line's own project percentage is applied separately,
then quantities are normalized to product UoM and summed. These are reporting
allocations, not a change to physical inventory reservations. The percentage
comes from the current PO line; refreshing follows a later distribution change.
Posted accounting amounts retain their own ledger allocations.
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

## Warehouse stock and quantity amounts

**Stock Qty** is the actual quantity on hand of the exact product variant visible
under the current user's permissions in the selected company's internal
warehouse locations. It includes reserved
stock and excludes stock owned by another party. It covers the company's
warehouses, with no project-allocation percentage applied to this physical
quantity. It therefore does not indicate stock reserved specifically for the
selected project.

The report reads stock with the current user's permissions. Services, products
whose inventory is not tracked, and unavailable stock access show a blank
quantity with an explanatory note. An inventory-tracked product with no stock
shows a real zero; negative on-hand quantities are retained. **Refresh Costing**
reloads stock quantities.

| Column | Calculation | Initial visibility |
| --- | --- | --- |
| SO Delivered Qty | Existing delivered quantity in the selected SO delivery scope | Shown, optional |
| Project PO Qty | Original linked PO quantity × project allocation | Shown, optional |
| Stock Qty | Actual owned internal quantity on hand in the selected company | Shown, optional |
| SO Delivered Amount | SO Delivered Qty × Allocated Unit Cost | Hidden, optional |
| Project PO Amount | Project PO Qty × Allocated Unit Cost | Hidden, optional |
| Stock Amount | Stock Qty × Allocated Unit Cost | Hidden, optional |

These three amounts are separate quantity-based reference values. They do not
change **Posted Cost**, the project totals or the accounting ledger. Stock
Amount uses the project's existing allocated rate; it is not Odoo's inventory
valuation. Calculations use the existing allocated unit cost and displayed
amounts follow the company currency precision.

Product Summary uses a common product UoM. Source details convert each SO, PO
or stock quantity into the accounting UoM before multiplying by the allocated
rate. An unavailable rate or incompatible UoM leaves the relevant amount blank.
Details can repeat the same stock/SO/PO context across bills, so their reference
amounts must not be added together as additional expenses.

The rate remains the existing allocated posted cost divided by accounting
quantity. For example, a posted project cost of 300 with accounting quantity 10
gives an allocated rate of 30. If Project PO Qty is 5, its requested reference
amount is 5 × 30 = 150. The authoritative posted project cost remains 300.

## Bottom column totals

Product Summary shows bottom totals for SO Delivered Qty, Project PO Qty,
Allocated Received Qty, Full PO Qty, Full Received Qty, Stock Qty, Accounting
Qty, SO Delivered Amount, Project PO Amount, Stock Amount, and Entries. The
existing Posted Cost total remains. Optional columns show their totals when
enabled. Allocated Unit Cost is a per-unit rate and has no sum footer.

The screen uses Odoo's native list totals for the product rows on the currently
loaded page. Excel Product Summary totals cover all exported rows. Quantity
totals add the row values in each column; if products use
different UoMs, those totals are not a single converted inventory measurement.
Unavailable blank values do not add to the totals, and credits/negative values
retain their sign. An all-unavailable column can show a zero footer; consult the
row quantity notes before treating it as a verified balance. Long footer amounts
can wrap so the full number and currency remain readable.

Cost Transactions and source-detail lists keep their posted-cost footer.
Their repeated SO/PO/stock context is not summed again; Product Summary provides
the corresponding consolidated column totals.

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

The selected SO limits delivery quantities. Costs, contract value and customer
invoices remain project-wide. Project value is confirmed SO value, not recognized
revenue. Invoiced values exclude VAT;
outstanding customer balances include VAT. Posted cost follows ledger treatment.

## Excel

Export Excel refreshes the report and creates **Product Summary**, **Cost
Details**, **Other Expenses**, **Summary**, and **Customer Invoices** sheets. It includes numbered
rows, code before product, source IDs, signed totals and quantity notes. Hidden
date/description/code columns can be unhidden in Excel. Formula-like source text
is written as text. The Other Expenses sheet is a subset of Cost Details, with
its count and signed subtotal also shown in Summary. The workbook totals
reconcile with the report snapshots.
Stock Qty and the three reference amount columns are also exported. The amount
columns start hidden and can be enabled in Excel; they do not enter posted-cost
totals.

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

5. Restart normally, reload the web client to load the new assets, open a
   Project or its Analytic Account, and click **Project Costing** → **Refresh
   Costing**. Adjust optional columns if this browser remembers older settings.

Upgrade the module; do not uninstall it to apply this update. Existing posted
accounting, PO lines, delivery records and costing configuration are not deleted
by this report/dashboard change. The ordinary upgrade updates the report
models and loads views/assets. No special accounting cleanup or migration script
is required for an installation already named `dvz_project_delivery_cost`.
The historical rename procedure is retained separately in LEGACY_RENAME_GUIDE.md.

## Dependencies

`base_setup`, `project`, `sale_stock`, `analytic`, `account`, `purchase`,
`dvz_project_purchase_report`; Python package `xlsxwriter`.

## Validation

See VALIDATION.md for executed checks and limitations. A live installation
against the user's database and browser interaction remain deployment checks.

## Reference workbook alignment (19.0.2.4.7)

`Export Excel` now follows `Project_Costing 12.07.26 (1).xlsx` for the
39-column Product Summary, including SALE MODULE and PURCHASE MODULE heading
bands and the exact original header sequence. Cost Details and Other Expenses
preserve their reference headings. The Odoo Product Summary list also follows
the available reference field order, with SO ordered/balance fields added.

The Excel Product Summary contains formulas for ordered/delivered/received
quantity differences and the reference costs calculated as quantity times
Unit Cost. These values are *not* replacements for `Allocated Cost`, `Direct
cost`, `Indirect cost` or the project's posted accounting totals.

For upgrades, install/upgrade module `dvz_project_delivery_cost` in Odoo 19
on a test database before promoting to production. Existing accounting and
posted transactions are never altered by the report export.


### 19.0.2.4.8 display adjustment
Product Description is displayed as Description; all SR headings now say SAR. Excel export labels and formats values as SAR only when the project currency is SAR. Five-sheet export sequence and formulas are preserved.


### 19.0.2.4.9 — List column visibility
Every visible Odoo costing list column can be toggled with the list column Show/Hide menu. The Excel export preserves all reference columns and allows Hide/Unhide through Excel.
