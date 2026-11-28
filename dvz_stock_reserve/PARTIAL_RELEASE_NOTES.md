# DVZ Stock Reserve 19.0.1.11.0

## Partial / full release

- Open **All Reserved Stock** and select either manual or standard/Sales Order stock move rows. Choose **Action > Partial / Full Unreserve**.
- Enter a release quantity for every selected move and an approval reason, confirm the unpicked/not-delivered acknowledgement.
- The normal Odoo 19 `stock.move.line.write({'quantity': ...})` mechanism adjusts the underlying reserved stock quants; physical On Hand does not change. No direct SQL, no deletion of stock moves.
- A released/held move retains the original demand (including sales order demand) and is protected against ordinary `_action_assign` stock allocation until an Inventory Manager chooses **Action > Allow Re-reservation**.
- Existing report columns and manual/automatic filters remain. Fully released/held rows remain visible in the unified register, and the new **Release History** menu gives an audit trail.
- Validated/done deliveries and picked stock cannot be unreserved through this wizard. Use the actual physical-return flow. Existing full-release button remains for manual reservations with its delivery/return handling.

## Important limitations

- Inventory Manager permission required to release or resume.
- Partial release DOES NOT reduce the confirmed Sales Order's demand; it releases the currently reserved quantity only. A move held from reservation must be explicitly resumed if it is to be delivered again.
- Existing reservations do not automatically gain a Project value if the original stock move lacked one. Use the existing Assign Project action.
- Serial/lot location details are preserved via core ORM; review tracked/packaged goods in a staging database first.
- Run end-to-end tests on a nonproduction copy. Odoo-runtime installation and stock transactions cannot be tested in this environment.
