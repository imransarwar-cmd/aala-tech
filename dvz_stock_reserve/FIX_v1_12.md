# v1.12 — Partial Release wizard missing Stock Move fix

Cause: the editable One2many default rows could be submitted with no required move_id.

Fix: action_dvz_partial_release now creates the TransientModel wizard with explicit move_ids and line_ids referencing stock.move IDs, then opens the existing wizard by res_id. The old default_get-generated rows are removed. No inventory records are altered merely by opening the wizard.

Test: Select one reserved stock move in All Reserved Stock > Actions > Partial / Full Unreserve. The row must show its Stock Move reference. Enter a reason, acknowledge not picked/delivered, set release quantity and press Release Selected Quantities. Verify reserved stock and release log before production rollout.
