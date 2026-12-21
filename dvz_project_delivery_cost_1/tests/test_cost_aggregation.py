"""Run without Odoo: python -m unittest discover -s tests -v."""

import copy
import importlib.util
from pathlib import Path
import unittest


MODULE = Path(__file__).resolve().parents[1] / 'models' / 'cost_aggregation.py'
SPEC = importlib.util.spec_from_file_location('dvz_cost_aggregation_tested', MODULE)
AGG = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AGG)


def cost(source_id, **changes):
    values = {
        'source_id': source_id, 'line_id': source_id + 1000,
        'product_id': 7, 'product_code': 'IQ5-IO-4UIO', 'product_name': 'Four point module',
        'expense_account_id': 20, 'uom_id': 1, 'amount': 600.0,
        'quantity': 6.0, 'category': 'direct', 'po_line_id': 51,
        'purchase_id': 5, 'move_id': 100 + source_id, 'journal_item_id': 200 + source_id,
        'partner_id': 4, 'date': '2026-08-20', 'description': 'Module cost',
    }
    values.update(changes)
    return values


def po(identifier=51, **changes):
    values = {'id': identifier, 'product_id': 7, 'po_ordered_qty': 14.0, 'po_received_qty': 10.0}
    values.update(changes)
    values.setdefault('po_full_ordered_qty', values['po_ordered_qty'])
    values.setdefault('po_full_received_qty', values['po_received_qty'])
    return values


def so(identifier=61, **changes):
    values = {'id': identifier, 'product_id': 7, 'so_delivered_qty': 6.0}
    values.update(changes)
    return values


def allocated_po(identifier=51, distribution=None, ordered=20, received=10):
    share = AGG.project_distribution_percent(distribution, 77) / 100.0
    return po(identifier, po_ordered_qty=ordered * share, po_received_qty=received * share,
              po_full_ordered_qty=ordered, po_full_received_qty=received)


class ProjectAllocationTests(unittest.TestCase):
    def test_partial_project_share_is_not_normalized_to_full_po(self):
        result = AGG.aggregate_cost_rows(
            [cost(1, amount=4320.77, quantity=20)], [so(so_delivered_qty=16)],
            [allocated_po(distribution={'77': 80})],
        )[0]
        self.assertEqual(result['po_ordered_qty'], 16)
        self.assertEqual(result['po_received_qty'], 8)
        self.assertEqual(result['po_full_ordered_qty'], 20)
        self.assertEqual(result['po_full_received_qty'], 10)
        self.assertEqual(result['po_full_ordered_qty'] - result['po_ordered_qty'], 4)
        self.assertEqual(result['amount'], 4320.77)
        self.assertEqual(result['quantity'], 20)
        self.assertAlmostEqual(result['unit_cost'], 216.0385)
        self.assertEqual(result['so_delivered_qty'], 16)

    def test_missing_or_other_project_is_zero_and_raw_qty_retained(self):
        for distribution in (None, False, {}, {'78': 80}, {'177': 80}):
            with self.subTest(distribution=distribution):
                result = AGG.aggregate_cost_rows([cost(1)], [], [allocated_po(distribution=distribution)])[0]
                self.assertEqual(result['po_ordered_qty'], 0)
                self.assertEqual(result['po_received_qty'], 0)
                self.assertEqual(result['po_full_ordered_qty'], 20)
                self.assertTrue(result['po_ordered_quantity_valid'])

    def test_full_share_preserves_full_quantities(self):
        result = AGG.aggregate_cost_rows([cost(1)], [], [allocated_po(distribution={'77': 100})])[0]
        self.assertEqual(result['po_ordered_qty'], 20)
        self.assertEqual(result['po_received_qty'], 10)

    def test_composite_key_applies_share_once_for_exact_account(self):
        percent = AGG.project_distribution_percent({'77,23': 80}, 77)
        self.assertEqual(percent, 80)
        self.assertEqual(AGG.project_distribution_percent({'77,77,23': 80}, 77), 80)
        self.assertEqual(AGG.project_distribution_percent({'177,23': 80}, 77), 0)

    def test_matching_composite_keys_sum_without_dividing_by_plan_count(self):
        distribution = {'77,23': 50, '77,24': 30, '88,23': 20}
        self.assertEqual(AGG.project_distribution_percent(distribution, 77), 80)
        self.assertEqual(AGG.project_distribution_percent({'77': 80, '23': 100}, 77), 80)

    def test_numeric_strings_and_whitespace_are_supported(self):
        self.assertEqual(AGG.project_distribution_percent({' 77, 23 ': '79.5', '77,24': 0.5}, '77'), 80)

    def test_invalid_distribution_never_becomes_full_allocation(self):
        invalid = [
            [], '80', {'77': None}, {'77': True}, {'77': 'unknown'},
            {'77': float('nan')}, {'77': float('inf')}, {'77': -1}, {'77': 101},
            {'77,': 80}, {'not_an_id': 80}, {'77': 80, '77,23': 30},
        ]
        for distribution in invalid:
            with self.subTest(distribution=distribution):
                with self.assertRaises(ValueError):
                    AGG.project_distribution_percent(distribution, 77)

    def test_multiple_pos_use_each_original_share_and_no_duplicate_quantities(self):
        first = allocated_po(distribution={'77': 80})
        second = allocated_po(52, distribution={'77': 50}, ordered=10, received=4)
        result = AGG.aggregate_cost_rows(
            [cost(1), cost(2), cost(3, po_line_id=52, purchase_id=6)], [so()],
            [first, dict(first), second],
        )[0]
        self.assertEqual(result['po_ordered_qty'], 21)
        self.assertEqual(result['po_received_qty'], 10)
        self.assertEqual(result['po_full_ordered_qty'], 30)
        self.assertEqual(result['po_full_received_qty'], 14)
        self.assertEqual(result['amount'], 1800)
        self.assertEqual(result['so_delivered_qty'], 6)

    def test_changed_current_distribution_changes_only_po_context(self):
        rows, sales = [cost(1, amount=4320.77, quantity=20)], [so(so_delivered_qty=16)]
        first = AGG.aggregate_cost_rows(rows, sales, [allocated_po(distribution={'77': 80})])[0]
        second = AGG.aggregate_cost_rows(rows, sales, [allocated_po(distribution={'77': 60})])[0]
        self.assertEqual((first['po_ordered_qty'], second['po_ordered_qty']), (16, 12))
        for key in ('amount', 'unit_cost', 'quantity', 'so_delivered_qty', 'source_ids'):
            self.assertEqual(first[key], second[key])

    def test_zero_project_share_can_be_valid_when_full_uom_is_unavailable(self):
        result = AGG.aggregate_cost_rows([cost(1)], [], [
            po(po_ordered_qty=0, po_received_qty=0, po_full_ordered_qty=None, po_full_received_qty=None),
        ])[0]
        self.assertTrue(result['po_ordered_quantity_valid'])
        self.assertFalse(result['po_full_ordered_quantity_valid'])
        self.assertEqual(result['amount'], 600)


class AggregationTests(unittest.TestCase):
    def test_repeated_source_id_is_counted_once(self):
        row = cost(1)
        summary = AGG.aggregate_cost_rows([row, dict(row)], [so()], [po()])
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]['amount'], 600.0)
        self.assertEqual(summary[0]['source_ids'], [1])
        self.assertEqual(summary[0]['source_line_ids'], [1001])

    def test_distinct_same_value_bills_are_not_deleted(self):
        result = AGG.aggregate_cost_rows([cost(1), cost(2)], [so()], [po()])[0]
        self.assertEqual(result['amount'], 1200.0)
        self.assertEqual(result['quantity'], 12.0)
        self.assertEqual(result['so_delivered_qty'], 6.0)
        self.assertEqual(result['po_ordered_qty'], 14.0)
        self.assertEqual(result['source_ids'], [1, 2])

    def test_partial_bills_count_po_line_once(self):
        result = AGG.aggregate_cost_rows(
            [cost(1), cost(2, amount=800.0, quantity=8.0)],
            [so(), so()], [po(), po()],
        )[0]
        self.assertEqual(result['amount'], 1400.0)
        self.assertEqual(result['quantity'], 14.0)
        self.assertEqual(result['unit_cost'], 100.0)
        self.assertEqual(result['po_ordered_qty'], 14.0)
        self.assertEqual(result['po_received_qty'], 10.0)
        self.assertEqual(result['so_delivered_qty'], 6.0)

    def test_refund_keeps_signed_cost_and_quantity(self):
        result = AGG.aggregate_cost_rows(
            [cost(1), cost(2, amount=800, quantity=8), cost(3, amount=-200, quantity=-2)],
            [so()], [po()],
        )[0]
        self.assertEqual((result['amount'], result['quantity'], result['unit_cost']), (1200, 12, 100))
        self.assertEqual(result['source_ids'], [1, 2, 3])

    def test_zero_net_quantity_retains_adjustment_and_has_no_unit_cost(self):
        result = AGG.aggregate_cost_rows(
            [cost(1), cost(2, amount=-500, quantity=-6)], [], [po()],
        )[0]
        self.assertEqual(result['amount'], 100)
        self.assertTrue(result['accounting_quantity_valid'])
        self.assertFalse(result['unit_cost_available'])
        self.assertIn('net accounting quantity is zero', result['quantity_warning'])

    def test_same_product_multiple_pos_count_each_unique_line(self):
        result = AGG.aggregate_cost_rows(
            [cost(1), cost(2, po_line_id=52, purchase_id=6), cost(3, po_line_id=52, purchase_id=6)],
            [so(), so(62, so_delivered_qty=4)],
            [po(), po(52, po_ordered_qty=3, po_received_qty=2)],
        )[0]
        self.assertEqual(result['po_ordered_qty'], 17)
        self.assertEqual(result['po_received_qty'], 12)
        self.assertEqual(result['so_delivered_qty'], 10)
        self.assertEqual(result['purchase_ids'], [5, 6])
        self.assertEqual(result['po_line_ids'], [51, 52])

    def test_already_allocated_amount_is_not_allocated_again(self):
        result = AGG.aggregate_cost_rows([cost(1, amount=4320.77, quantity=20)], [so(so_delivered_qty=16)], [po()])[0]
        self.assertEqual(result['amount'], 4320.77)
        self.assertAlmostEqual(result['unit_cost'], 216.0385)
        self.assertEqual(result['so_delivered_qty'], 16)

    def test_no_product_expenses_split_by_account_and_unit(self):
        rows = [
            cost(1, product_id=False, po_line_id=False, purchase_id=False),
            cost(2, product_id=False, po_line_id=False, purchase_id=False),
            cost(3, product_id=False, po_line_id=False, purchase_id=False, expense_account_id=21),
            cost(4, product_id=False, po_line_id=False, purchase_id=False, uom_id=2),
        ]
        result = AGG.aggregate_cost_rows(rows)
        self.assertEqual(len(result), 3)
        self.assertEqual(sum(group['amount'] for group in result), 2400)
        self.assertTrue(all(not group['product_id'] for group in result))

    def test_missing_account_never_merges_unrelated_no_product_sources(self):
        rows = [cost(i, product_id=False, expense_account_id=False, po_line_id=False) for i in (1, 2)]
        self.assertEqual(len(AGG.aggregate_cost_rows(rows)), 2)

    def test_unsafe_accounting_unit_keeps_full_cost(self):
        result = AGG.aggregate_cost_rows([cost(1), cost(2, quantity=None)], [], [po()])[0]
        self.assertEqual(result['amount'], 1200)
        self.assertFalse(result['accounting_quantity_valid'])
        self.assertFalse(result['unit_cost_available'])
        self.assertEqual(result['quantity'], 0)
        self.assertTrue(result['quantity_warning'])

    def test_mixed_unconverted_product_units_do_not_create_false_rate(self):
        result = AGG.aggregate_cost_rows([cost(1), cost(2, uom_id=2)], [], [po()])[0]
        self.assertEqual(result['amount'], 1200)
        self.assertFalse(result['accounting_quantity_valid'])
        self.assertFalse(result['uom_id'])

    def test_context_unit_failures_not_shown_as_real_zero(self):
        result = AGG.aggregate_cost_rows(
            [cost(1)], [so(so_delivered_qty=None)],
            [po(po_ordered_qty=None, po_received_qty=None)],
        )[0]
        self.assertFalse(result['so_quantity_valid'])
        self.assertFalse(result['po_ordered_quantity_valid'])
        self.assertFalse(result['po_received_quantity_valid'])
        self.assertEqual(result['amount'], 600)

    def test_known_zero_quantities_remain_valid(self):
        result = AGG.aggregate_cost_rows(
            [cost(1)], [so(so_delivered_qty=0)], [po(po_ordered_qty=0, po_received_qty=0)],
        )[0]
        self.assertTrue(result['so_quantity_valid'])
        self.assertTrue(result['po_ordered_quantity_valid'])
        self.assertTrue(result['po_received_quantity_valid'])

    def test_missing_po_snapshot_is_flagged(self):
        result = AGG.aggregate_cost_rows([cost(1)])[0]
        self.assertFalse(result['po_ordered_quantity_valid'])
        self.assertTrue(result['quantity_warning'])

    def test_credit_and_direct_indirect_costs_reconcile(self):
        rows = [cost(1), cost(2, category='indirect', amount=95), cost(3, amount=-100)]
        result = AGG.aggregate_cost_rows(rows, [], [po()])[0]
        self.assertEqual(result['category'], 'mixed')
        self.assertEqual(result['direct_cost'], 500)
        self.assertEqual(result['indirect_cost'], 95)
        self.assertEqual(result['amount'], 595)

    def test_distinct_variants_same_product_code_stay_separate(self):
        result = AGG.aggregate_cost_rows([cost(1), cost(2, product_id=8, po_line_id=False)])
        self.assertEqual(len(result), 2)
        self.assertEqual([row['row_number'] for row in result], [1, 2])

    def test_repeated_refresh_is_deterministic_and_inputs_are_unmodified(self):
        rows = [cost(2), cost(1), cost(1)]
        sales = [so(), so()]
        purchases = [po(), po()]
        original = copy.deepcopy((rows, sales, purchases))
        first = AGG.aggregate_cost_rows(rows, sales, purchases)
        second = AGG.aggregate_cost_rows(rows, sales, purchases)
        self.assertEqual(first, second)
        self.assertEqual((rows, sales, purchases), original)

    def test_conflicting_source_identity_fails_instead_of_hiding_cost(self):
        with self.assertRaisesRegex(ValueError, 'Conflicting values'):
            AGG.aggregate_cost_rows([cost(1), cost(1, amount=601)])

    def test_wrong_product_purchase_line_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'different product'):
            AGG.aggregate_cost_rows([cost(1)], [], [po(product_id=999)])

    def test_delivered_returns_are_not_clamped(self):
        result = AGG.aggregate_cost_rows([cost(1)], [so(so_delivered_qty=-2)], [po()])[0]
        self.assertEqual(result['so_delivered_qty'], -2)


if __name__ == '__main__':
    unittest.main()
