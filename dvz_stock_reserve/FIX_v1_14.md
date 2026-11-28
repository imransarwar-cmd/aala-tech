# v1.14 — Outgoing deliveries visibility

The All Reserved Stock action previously required the source location to be internal and limited states to a fixed list. That inadvertently hides Sales Order pickings with source locations other than internal and new draft moves.

This revision includes all undelivered/uncancelled moves with positive demand when their operation type is outgoing or internal, or they are manual DVZ reservations. It still excludes incoming vendor receipts by default.

This report now covers *open stock requirements*, not strictly reserved quantities. A move with zero reserved quantity is shown as Not Reserved. Completed deliveries remain excluded.

To diagnose WH/OUT/01790 if still missing, check stock_picking and stock_move rows/status and whether the installed menu action has the new domain. The custom addon cannot show a stock.move record that does not exist.
