# 19.0.2.4.11 — Include missing completed customer delivery lines

Scope-limited correction to the Delivery Costing list:
- Previously, a `Done` customer delivery move was discarded if `sale_line_id` was empty, even when its picking was explicitly connected to a Sales Order. Such moves are now linked through the picking or procurement group when possible.
- If a picking-only line does not have a Sales Order unit price, the delivered quantity is retained with a zero reference sales value, rather than inventing a price.
- Newly completed sales deliveries are synchronized automatically after the stock move is marked Done. A sync error is logged without cancelling the warehouse validation.
- A post-upgrade migration attempts to backfill missing historic Done customer delivery moves, subject to existing project costing scope and company rules.
- No changes to costing formulas, views, menus, reports, record security or accounting source data.

**Still excluded:** unvalidated deliveries, internal transfers, returns to stock, records without any explicit sales/project attribution, disabled projects and inaccessible companies. These are not proven project customer deliveries.
