# v19.0.2.2.4 – SO Delivered Lines link

- Adds **Open Delivered Lines** icon next to **SO Delivered Qty** in the Project Costing One2many list.
- Shows the icon only when completed customer-bound `stock.move` records can be found for the exact Sales Order and product.
- The action opens only those completed moves, not PO receipts, unrelated Sales Orders, or other products.
- SO Delivered Qty remains the existing `sale.order.line.qty_delivered` total; some service/manual-delivery quantities may not have linked stock moves (no icon for those).
- Does not change financial calculations, posted accounting, stock reservations, or SO delivered quantities.

Test on staging: open Project Costing from an SO, click a delivery-line icon for a product with validated delivery, and confirm the returned moves match Sales Order, product, picking and state. Check a zero-delivery product has no icon.
