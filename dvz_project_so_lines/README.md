# All SO Lines for Odoo 19

This companion adds one tab to Project Costing. It uses the existing project's confirmed sales orders. The original add-on, Product Summary, Cost Transactions, cost calculations and Excel export stay in place.

## Install

1. Keep the existing `dvz_project_delivery_cost` folder. This companion was checked against version `19.0.2.4.13`.
2. Extract the `dvz_project_so_lines` folder alongside it on the Odoo add-ons path. Restart the Odoo service.
3. In developer mode, go to **Apps → Update Apps List**. Clear the default Apps filter, search for **DVZ Project Costing - All SO Lines** and install the companion only.
4. In **Sales → Costing → Project Costing**, choose the project and, optionally, one **SO Delivery Scope**. Select **Refresh Costing** and open **All SO Lines**. Clear the SO filter to see every confirmed order for that project in the selected company.

## Read one line

Select **Details** on a row to open the sales order description and quantities in a read-only window. Select **Close** to return. The truck opens completed customer transfers linked to this exact line and visible to the current user. Missing transfer references do not hide the order line.

- The row number starts at 1 for each SO. The original sequence and line ID set the order. Repeated product codes keep their own rows.
- Sale Order Qty comes from `sale.order.line.product_uom_qty`. SO Delivered Qty comes from that same line's `qty_delivered`, including partial or service deliveries recorded on the SO. A zero stays visible.
- Remaining Qty equals ordered minus delivered in the line's unit. A negative quantity means the delivery exceeded the order.
- Section headings, subsections, notes and down payments appear in the original sequence. They count toward total rows. Their quantity cells are blank.
- The list displays 100 rows per page. Use the pager for longer orders. Access rules still apply.

Product Summary groups accounting costs by product. A line without a matching cost, or a second line for the same product, can therefore appear separately here even when it has no separate Product Summary row.

## Check after installation

Compare a project with repeated items, a partial delivery and an undelivered item against its Sales Order. Open Details on the two repeated items to verify that the quantities are independent. Check that the existing Excel export still matches the same project data. The companion creates no sales, accounting or stock records.

To run the offline checks from the companion folder, use `python3 -B -m unittest discover -s tests -v`. The checks use small sample records and XML inspection. A live installation still needs verification on your Odoo server.
