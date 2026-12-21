"""Execute real backend methods against small read-only record fixtures.

These tests cover routing, unit conversion, refresh replacement commands and
XLSX content without claiming to exercise Odoo's registry/database lifecycle.
Run: python -m unittest discover -s tests -v
"""
import ast
import base64
import datetime
import io
import importlib.util
from math import fsum
from pathlib import Path
from types import MethodType, SimpleNamespace
import unittest

import openpyxl
import xlsxwriter

from test_cost_aggregation import AGG


SOURCE = Path(__file__).resolve().parents[1] / 'models' / 'cost_summary.py'
TREE = ast.parse(SOURCE.read_text())
SPEC = importlib.util.spec_from_file_location('sale_descriptions', SOURCE.with_name('sale_descriptions.py'))
DESCRIPTIONS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DESCRIPTIONS)


class Command:
    @staticmethod
    def create(values):
        return (0, 0, values)

    @staticmethod
    def clear():
        return (5, 0, 0)

    @staticmethod
    def set(identifiers):
        return (6, 0, identifiers)


NAMESPACE = {
    'SaleDescriptions': DESCRIPTIONS.SaleDescriptions,
    'base64': base64, 'io': io, 'fsum': fsum, 'xlsxwriter': xlsxwriter,
    '_': lambda text: text, 'UserError': ValueError, 'AccessError': PermissionError,
    'fields': SimpleNamespace(Command=Command, Date=SimpleNamespace(to_date=lambda value: value)),
    '_READ_ONLY_CONTEXT': {'create': False, 'edit': False, 'delete': False},
    '_REPORT_SAR_RATES': {'SAR': 1.0, 'USD': 3.75, 'EUR': 4.05, 'AED': 1.02, 'GBP': 4.75},
    'aggregate_cost_rows': AGG.aggregate_cost_rows, 'unique_cost_rows': AGG.unique_cost_rows,
    'project_distribution_percent': AGG.project_distribution_percent,
    'quantity_rate_amount': AGG.quantity_rate_amount,
    '_header_account': lambda order: order.header_account,
}


def function(name, class_name=None):
    parent = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == class_name) if class_name else TREE
    node = next(node for node in parent.body if isinstance(node, ast.FunctionDef) and node.name == name)
    node = ast.fix_missing_locations(ast.parse(ast.unparse(node)).body[0])
    node.decorator_list = []
    target = '%s__%s' % (class_name, name) if class_name else name
    node.name = target
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), NAMESPACE)
    return NAMESPACE[target]


for helper in ('_currency_label', '_report_stock_balance', '_report_rate', '_source_action', '_line_uom', '_po_project_percent', '_other_expense_reason', '_normalized_quantity'):
    function(helper)


class Record(SimpleNamespace):
    def __getitem__(self, key):
        return getattr(self, key)


class Records(list):
    def __init__(self, name, rows=(), allow_read=True):
        super().__init__(rows)
        self._name = name
        self.allow_read = allow_read
        self.access_checks = []

    @property
    def ids(self):
        return [row.id for row in self]

    @property
    def id(self):
        return self[0].id if self else False

    def __getattr__(self, name):
        if len(self) == 1:
            return getattr(self[0], name)
        if not self:
            return False
        raise AttributeError(name)

    def mapped(self, name):
        values = []
        for row in self:
            item = row
            for component in name.split('.'):
                item = getattr(item, component)
            values.extend(item if isinstance(item, Records) else [item])
        values = [value for value in values if value is not False and value is not None]
        if values and hasattr(values[0], '_name'):
            unique = {value.id: value for value in values}
            return Records(values[0]._name, unique.values())
        if not values and name in ('purchase_id', 'po_line_id', 'analytic_line_id', 'journal_item_id', 'move_id', 'order_line', 'invoice_ids', 'product_id'):
            model = {'purchase_id': 'purchase.order', 'po_line_id': 'purchase.order.line',
                     'analytic_line_id': 'account.analytic.line', 'journal_item_id': 'account.move.line',
                     'move_id': 'account.move', 'order_line': 'sale.order.line', 'invoice_ids': 'account.move',
                     'product_id': 'product.product'}[name]
            return Records(model)
        return values

    def filtered(self, predicate):
        return Records(self._name, [record for record in self if predicate(record)])

    def exists(self):
        return self

    def check_access(self, operation):
        self.access_checks.append(operation)
        if not self.allow_read:
            raise PermissionError('read denied')


def record(model, identifier, **values):
    return Record(_name=model, id=identifier, **values)


def linked(model, identifier, **values):
    return Records(model, [record(model, identifier, **values)])


class Unit:
    _fields = {'relative_uom_id': object()}

    def __init__(self, identifier, factor=1, parent=False):
        self.id = identifier
        self.factor = factor
        self.relative_uom_id = parent
        self.conversions = []

    def _compute_quantity(self, quantity, target, round=True):
        self.conversions.append(round)
        return quantity * self.factor / target.factor


class SourceActionTests(unittest.TestCase):
    def test_one_exact_source_opens_form_with_read_access_check(self):
        lines = linked('purchase.order.line', 81, display_name='Exact line')
        action = function('_source_action')(lines)
        self.assertEqual(action['res_model'], 'purchase.order.line')
        self.assertEqual(action['res_id'], 81)
        self.assertEqual(action['domain'], [('id', 'in', [81])])
        self.assertEqual(action['view_mode'], 'form')
        self.assertEqual(lines.access_checks, ['read'])
        self.assertEqual(action['context'], NAMESPACE['_READ_ONLY_CONTEXT'])

    def test_multiple_exact_sources_open_restricted_list(self):
        lines = Records('account.analytic.line', [
            record('account.analytic.line', 12), record('account.analytic.line', 35),
        ])
        action = function('_source_action')(lines, 'Exact Analytic Entries')
        self.assertEqual(action['domain'], [('id', 'in', [12, 35])])
        self.assertEqual(action['view_mode'], 'list,form')
        self.assertNotIn('res_id', action)

    def test_source_access_denied_early(self):
        with self.assertRaises(PermissionError):
            function('_source_action')(Records('account.analytic.line', [record('account.analytic.line', 1)], False))

    def test_product_po_line_action_uses_only_unique_linked_line_ids(self):
        po_a = record('purchase.order.line', 81)
        po_b = record('purchase.order.line', 99)
        detail = Records('dvz.delivery.cost.summary.line', [
            record('dvz.delivery.cost.summary.line', 1, po_line_id=po_a),
            record('dvz.delivery.cost.summary.line', 2, po_line_id=po_a),
            record('dvz.delivery.cost.summary.line', 3, po_line_id=po_b),
        ])
        fixture = SimpleNamespace(ensure_one=lambda: None, source_line_ids=detail)
        action = function('action_open_purchase_lines', 'CostProductLine')(fixture)
        self.assertEqual(action['domain'], [('id', 'in', [81, 99])])
        self.assertEqual(action['res_model'], 'purchase.order.line')

    def test_detail_analytic_action_keeps_exact_id(self):
        fixture = SimpleNamespace(
            ensure_one=lambda: None,
            analytic_line_id=linked('account.analytic.line', 900, display_name='Original analytic posting'),
        )
        action = function('action_open_analytic_line', 'CostSummaryLine')(fixture)
        self.assertEqual(action['res_id'], 900)
        self.assertEqual(action['res_model'], 'account.analytic.line')


class UnitConversionTests(unittest.TestCase):
    def test_reference_unit_conversion_preserves_precision_and_return_sign(self):
        each = Unit(1)
        dozen = Unit(2, 12, each)
        convert = function('_normalized_quantity')
        self.assertEqual(convert(1.5, dozen, each), 18)
        self.assertEqual(convert(-0.5, dozen, each), -6)
        self.assertEqual(dozen.conversions, [False, False])

    def test_odoo19_unrelated_reference_roots_are_rejected(self):
        self.assertIsNone(function('_normalized_quantity')(4, Unit(1), Unit(2)))

    def test_known_zero_and_missing_units_are_distinguished(self):
        convert = function('_normalized_quantity')
        self.assertEqual(convert(0, False, False), 0)
        self.assertIsNone(convert(1, False, Unit(1)))


class ProjectQuantityMethodTests(unittest.TestCase):
    def test_detail_uses_original_po_project_share_and_retains_raw_quantities(self):
        unit = Unit(1)
        po_line = record('purchase.order.line', 81, display_name='P01016 line',
                         analytic_distribution={'77': 80}, product_qty=20, qty_received=10,
                         product_uom_id=unit, _fields={'product_uom_id': object()})
        detail = record('dvz.delivery.cost.summary.line', 1, po_line_id=po_line,
                        wizard_id=SimpleNamespace(account_id=record('account.analytic.account', 77)),
                        amount=4320.77, quantity=20, so_delivered_qty=16)
        compute = function('_compute_po_quantity', 'CostSummaryLine')
        compute([detail])
        self.assertEqual(detail.po_project_percent, 80)
        self.assertEqual((detail.po_ordered_qty, detail.po_received_qty), (16, 8))
        self.assertEqual((detail.po_full_ordered_qty, detail.po_full_received_qty), (20, 10))
        self.assertEqual((detail.amount, detail.quantity, detail.so_delivered_qty), (4320.77, 20, 16))
        po_line.analytic_distribution = {'77': 60}
        compute([detail])
        self.assertEqual(detail.po_ordered_qty, 12)
        self.assertEqual(detail.amount, 4320.77)

    def test_malformed_po_distribution_raises_clear_source_error(self):
        po_line = record('purchase.order.line', 81, display_name='P01016 line', analytic_distribution={'77': 'bad'})
        with self.assertRaisesRegex(ValueError, 'Cannot calculate project quantities for PO line P01016 line'):
            function('_po_project_percent')(po_line, record('account.analytic.account', 77))

    def test_product_builder_allocates_unique_po_before_unrounded_uom_conversion(self):
        unit = Unit(1)
        dozen = Unit(2, 12, unit)
        product = record('product.product', 7, uom_id=unit)
        po_line = record('purchase.order.line', 81, display_name='P01016 line',
                         analytic_distribution={'77': 80}, product_qty=2, qty_received=1,
                         product_id=product, product_uom_id=dozen, _fields={'product_uom_id': object()})
        details = Records('dvz.delivery.cost.summary.line', [
            record('dvz.delivery.cost.summary.line', identifier,
                   product_id=product, uom_id=unit, quantity=6, amount=600,
                   analytic_line_id=record('account.analytic.line', identifier),
                   journal_item_id=record('account.move.line', identifier + 10),
                   product_name='Module', dvz_product_code='IQ5-IO-4UIO', dvz_product_description='Source cost',
                   expense_account_id=record('account.account', 10), category='direct',
                   po_line_id=po_line, purchase_id=record('purchase.order', 8),
                   move_id=record('account.move', identifier + 20), partner_id=record('res.partner', 1),
                   date=datetime.date(2026, 8, 20), description='Posted cost')
            for identifier in (1, 2)
        ])
        sales = Records('sale.order.line', [record('sale.order.line', 15, qty_delivered=16, name='SO item 15', display_type=False, is_downpayment=False,
                        product_id=product, product_uom_id=unit, _fields={'product_uom_id': object()})])
        fixture = SimpleNamespace(ensure_one=lambda: None, line_ids=details,
                                  account_id=record('account.analytic.account', 77),
                                  _scope_sale_lines=lambda: sales,
                                  _stock_snapshots=lambda products: ({7: (0, False, 'Stock not required by this fixture')}, ''))
        fixture.write = lambda values: fixture.__dict__.update({'written': values})
        function('_build_product_lines', 'CostSummary')(fixture)
        rows = [command[2] for command in fixture.written['product_line_ids'] if command[0] == 0]
        self.assertEqual(len(rows), 1)
        result = rows[0]
        self.assertNotIn('dvz_product_description', result)
        self.assertEqual(result['dvz_cost_description_text'], 'SO item 15')
        self.assertAlmostEqual(result['po_ordered_qty'], 19.2)
        self.assertTrue(result['stock_quantity_valid'])
        self.assertAlmostEqual(result['stock_qty'], 3.2)  # 19.2 purchased - 16 delivered
        self.assertAlmostEqual(result['po_received_qty'], 9.6)
        self.assertEqual((result['po_full_ordered_qty'], result['po_full_received_qty']), (24, 12))
        self.assertEqual((result['amount'], result['quantity'], result['so_delivered_qty']), (1200, 12, 16))
        self.assertEqual(result['source_line_ids'], [(6, 0, [1, 2])])
        self.assertEqual(dozen.conversions, [False, False, False, False])


class StockAndReferenceAmountTests(unittest.TestCase):
    def stock_fixture(self, deny=False):
        products = Records('product.product', [
            record('product.product', identifier, type='service' if identifier == 10 else 'consu',
                   is_storable=identifier in (7, 8, 9), product_tmpl_id=1)
            for identifier in (7, 8, 9, 10, 11)
        ])
        class Quant:
            def __init__(self):
                self.calls = []
                self.access_checks = []
                self.context = None
            def with_context(self, context):
                self.context = context
                return self
            def check_access(self, operation):
                self.access_checks.append(operation)
                if deny:
                    raise PermissionError('Stock ACL denied')
            def _read_group(self, domain, groupby, aggregates):
                self.calls.append((domain, groupby, aggregates))
                # Product 7: 10 on-hand (7 reserved), plus -2 on-hand = 8.
                # Exclude company 2, supplier-location and consigned quantities.
                raw = [(7, 1, 'internal', False, 10, 7), (7, 1, 'internal', False, -2, 0),
                       (7, 2, 'internal', False, 40, 0), (7, 1, 'supplier', False, 100, 0),
                       (7, 1, 'internal', 44, 50, 0), (8, 1, 'internal', False, -3, 0),
                       (10, 1, 'internal', False, 99, 0)]
                criteria = {field: value for field, operation, value in domain}
                totals = {}
                for product_id, company, usage, owner, quantity, reserved in raw:
                    if (product_id in criteria['product_id'] and company == criteria['company_id']
                            and usage == criteria['location_id.usage'] and owner == criteria['owner_id']):
                        totals[product_id] = totals.get(product_id, 0) + quantity
                return [(next(product for product in products if product.id == identifier), amount)
                        for identifier, amount in totals.items()]
        quant = Quant()
        class Environment(dict):
            pass
        env = Environment({'stock.quant': quant})
        env.context = {'warehouse': 99, 'location': 50, 'owner_id': 44, 'to_date': '2000-01-01',
                       'allowed_company_ids': [1, 2], 'lang': 'en_US', 'tz': 'UTC'}
        fixture = SimpleNamespace(ensure_one=lambda: None, env=env, company_id=record('res.company', 1), total_cost=500)
        return fixture, products, quant

    def test_stock_is_exact_variant_owned_internal_company_on_hand_in_one_query(self):
        fixture, products, quant = self.stock_fixture()
        snapshots, warning = function('_stock_snapshots', 'CostSummary')(fixture, products)
        self.assertEqual(snapshots[7][:2], (8, True))
        self.assertEqual(snapshots[8][:2], (-3, True))
        self.assertEqual(snapshots[9][:2], (0, True))
        self.assertFalse(snapshots[10][1])
        self.assertFalse(snapshots[11][1])
        self.assertTrue(snapshots[10][2])
        self.assertTrue(snapshots[11][2])
        self.assertEqual(len(quant.calls), 1)
        self.assertEqual(quant.calls[0], ([('product_id', 'in', [7, 8, 9]), ('company_id', '=', 1),
                                        ('location_id.usage', '=', 'internal'), ('owner_id', '=', False)],
                                       ['product_id'], ['quantity:sum']))
        self.assertEqual(quant.context, {'allowed_company_ids': [1], 'active_test': False, 'lang': 'en_US', 'tz': 'UTC'})
        self.assertEqual(quant.access_checks, ['read'])
        self.assertFalse(warning)

    def test_stock_access_failure_marks_unavailable_and_keeps_accounting(self):
        fixture, products, quant = self.stock_fixture(deny=True)
        snapshots, warning = function('_stock_snapshots', 'CostSummary')(fixture, products)
        self.assertTrue(warning)
        self.assertTrue(all(not snapshots[identifier][1] for identifier in (7, 8, 9)))
        self.assertEqual(fixture.total_cost, 500)
        self.assertEqual(quant.calls, [])

    def test_services_and_untracked_products_need_no_stock_query(self):
        fixture, products, quant = self.stock_fixture()
        snapshots, unused = function('_stock_snapshots', 'CostSummary')(fixture, products.filtered(lambda product: product.id in (10, 11)))
        self.assertFalse(snapshots[10][1])
        self.assertFalse(snapshots[11][1])
        self.assertEqual(quant.access_checks, [])
        self.assertEqual(quant.calls, [])

    def test_detail_reuses_stock_snapshot_without_a_second_query(self):
        unit = Unit(1)
        product = record('product.product', 7, uom_id=unit)
        service = record('product.product', 10, uom_id=unit)
        wizard = SimpleNamespace(product_line_ids=[
            SimpleNamespace(product_id=product, stock_qty=8, stock_quantity_valid=True, uom_id=unit),
            SimpleNamespace(product_id=service, stock_qty=0, stock_quantity_valid=False, uom_id=unit),
        ])
        lines = [SimpleNamespace(product_id=item, wizard_id=wizard) for item in (product, product, service)]
        function('_compute_stock_quantity', 'CostSummaryLine')(lines)
        self.assertEqual([line.stock_qty for line in lines], [8, 8, 0])
        self.assertEqual([line.stock_quantity_valid for line in lines], [True, True, False])
        self.assertTrue(all(line.stock_uom_id == unit for line in lines))

    def test_reference_amounts_use_existing_allocated_rate_without_extra_share(self):
        line = SimpleNamespace(so_delivered_qty=2, so_quantity_valid=True,
            po_ordered_qty=5, po_ordered_quantity_valid=True, po_received_qty=3, po_received_quantity_valid=True, stock_qty=8, stock_quantity_valid=True,
            unit_cost=30, unit_cost_available=True, amount=300)
        function('_compute_reference_amounts', 'CostProductLine')([line])
        self.assertEqual((line.so_delivered_amount, line.po_ordered_amount, line.stock_amount), (60, 150, 240))
        self.assertEqual(line.amount, 300)
        self.assertTrue(line.po_ordered_amount_valid)

    def test_detail_reference_amounts_convert_native_uoms_without_rounding(self):
        unit = Unit(1)
        dozen, pack = Unit(2, 12, unit), Unit(3, 6, unit)
        line = SimpleNamespace(so_delivered_qty=2, so_uom_id=dozen, so_quantity_warning=False,
            po_ordered_qty=5, po_received_qty=3, po_uom_id=pack, stock_qty=8, stock_uom_id=unit, stock_quantity_valid=True,
            quantity=20, uom_id=unit, unit_cost=3, amount=60)
        compute = function('_compute_reference_amounts', 'CostSummaryLine')
        compute([line])
        self.assertEqual((line.so_delivered_amount, line.po_ordered_amount, line.stock_amount), (72, 90, 24))
        self.assertEqual(dozen.conversions, [False])
        self.assertEqual(pack.conversions, [False, False])
        line.so_uom_id = Unit(99)
        compute([line])
        self.assertFalse(line.so_delivered_amount_valid)
        line.quantity = 0
        compute([line])
        self.assertFalse(line.po_ordered_amount_valid)
        self.assertFalse(line.stock_amount_valid)
        self.assertEqual(line.amount, 60)

    def test_reference_zero_negative_and_unavailable_values(self):
        self.assertEqual(AGG.quantity_rate_amount(0, 30), (0, True))
        self.assertEqual(AGG.quantity_rate_amount(-3, 30), (-90, True))
        self.assertEqual(AGG.quantity_rate_amount(5, 0), (0, True))
        self.assertEqual(AGG.quantity_rate_amount(5, 30, quantity_valid=False), (0, False))
        self.assertEqual(AGG.quantity_rate_amount(5, 30, rate_valid=False), (0, False))
        self.assertEqual(AGG.quantity_rate_amount(None, 30), (0, False))
        self.assertEqual(AGG.quantity_rate_amount(5, float('nan')), (0, False))


class ScopeTests(unittest.TestCase):
    def fixture(self):
        company = object()
        product = object()
        first = record('sale.order.line', 11, product_id=product, display_type=False, is_downpayment=False, company_id=company)
        second = record('sale.order.line', 12, product_id=product, display_type=False, is_downpayment=False, company_id=company)
        heading = record('sale.order.line', 13, product_id=False, display_type='line_section', is_downpayment=False, company_id=company)
        orders = Records('sale.order', [
            record('sale.order', 1, order_line=Records('sale.order.line', [first, heading])),
            record('sale.order', 2, order_line=Records('sale.order.line', [second])),
        ])
        fixture = SimpleNamespace(ensure_one=lambda: None, company_id=company, sale_order_id=Records('sale.order'), order_ids=orders)
        return fixture, product

    def test_project_scope_includes_all_orders_when_no_so_selected(self):
        fixture, product = self.fixture()
        lines = function('_scope_sale_lines', 'CostSummary')(fixture, product)
        self.assertEqual(lines.ids, [11, 12])

    def test_selected_so_limits_delivery_quantity_scope(self):
        fixture, product = self.fixture()
        fixture.sale_order_id = Records('sale.order', [fixture.order_ids[1]])
        lines = function('_scope_sale_lines', 'CostSummary')(fixture, product)
        self.assertEqual(lines.ids, [12])


class RefreshTests(unittest.TestCase):
    def fixture(self):
        currency = record('res.currency', 1, _convert=lambda amount, *args: amount)
        company = record('res.company', 1, currency_id=currency)
        account = record('account.analytic.account', 77, company_id=company)
        product = record('product.product', 7, type='consu')
        expense = record('account.account', 10, account_type='expense_direct_cost')
        partner = record('res.partner', 4)
        po = record('purchase.order', 8)
        po_line = record('purchase.order.line', 81, product_id=product, order_id=po)
        order = record('sale.order', 11, header_account=account, company_id=company, currency_id=currency,
                       amount_untaxed=2000, date_order=datetime.date(2026, 6, 1),
                       invoice_ids=Records('account.move'), order_line=Records('sale.order.line'))
        orders = Records('sale.order', [order])
        analytics = []
        for identifier, amount, quantity in [(1, -600, 6), (2, 100, -1)]:
            move = record('account.move', identifier + 30, state='posted', move_type='in_invoice',
                          partner_id=partner, payment_state='not_paid')
            journal_item = record('account.move.line', identifier + 20,
                                  _fields={'purchase_line_id': object()}, move_id=move,
                                  product_id=product, account_id=expense, purchase_line_id=po_line)
            analytics.append(record('account.analytic.line', identifier,
                                    _fields={'move_line_id': object(), 'product_uom_id': object()},
                                    move_line_id=journal_item, amount=amount, unit_amount=quantity,
                                    product_uom_id=record('uom.uom', 1),
                                    date=datetime.date(2026, 8, 20), name='Original posting'))
        # Simulate accidental repeated traversal of one source: never bill it twice.
        analytics.append(analytics[0])
        class Environment(dict):
            pass
        env = Environment({
            'sale.order': SimpleNamespace(search=lambda *args, **kwargs: orders),
            'account.analytic.line': SimpleNamespace(search=lambda *args, **kwargs: Records('account.analytic.line', analytics)),
            'dvz.project.delivery.cost.line': SimpleNamespace(search_count=lambda domain: 3),
        })
        env.companies = [company]
        fixture = SimpleNamespace(
            env=env, ensure_one=lambda: None, company_id=company, account_id=account,
            currency_id=currency, sale_order_id=Records('sale.order'), so_products_only=False,
            name='Project Costing', _name='dvz.delivery.cost.summary', id=1,
            detail_rows=[{'old': True}], build_count=0,
        )
        fixture._analytic_domain = MethodType(function('_analytic_domain', 'CostSummary'), fixture)
        fixture._delivery_cost_domain = MethodType(function('_delivery_cost_domain', 'CostSummary'), fixture)
        def write(values):
            fixture.last_write = values
            for command in values.get('line_ids', []):
                if command[0] == 5:
                    fixture.detail_rows = []
                elif command[0] == 0:
                    fixture.detail_rows.append(dict(command[2]))
            for key in ('total_cost', 'direct_cost', 'indirect_cost', 'transaction_count', 'project_value', 'note'):
                if key in values:
                    setattr(fixture, key, values[key])
        fixture.write = write
        fixture._build_product_lines = lambda: setattr(fixture, 'build_count', fixture.build_count + 1)
        fixture._refresh_product_report_values = lambda: None
        return fixture, order

    def test_unlabelled_cogs_displays_linked_sales_description_and_preserves_amounts(self):
        fixture, order = self.fixture()
        product = record('product.product', 17, name='Control panel', default_code='CP')
        order.order_line = linked('sale.order.line', 901, name='CP\nRoof extract fan',
                                  product_id=product, display_type=False, is_downpayment=False)
        journal = fixture.env['account.analytic.line'].search([])[0].move_line_id
        journal.product_id = Records('product.product')
        journal.purchase_line_id = False
        journal._fields['sale_line_ids'] = True
        journal.sale_line_ids = order.order_line
        function('action_refresh', 'CostSummary')(fixture)
        row = fixture.detail_rows[0]
        self.assertNotIn('dvz_product_description', row)
        self.assertEqual(row['dvz_cost_description_text'], 'CP\nRoof extract fan')
        self.assertEqual(row['dvz_display_product_id'], 17)
        self.assertFalse(row['product_id'])
        self.assertEqual(row['other_expense_reason'], 'no_product')
        self.assertEqual((row['amount'], fixture.total_cost), (600, 500))

    def test_laser_printer_description_is_plain_text_on_repeated_refresh(self):
        fixture, order = self.fixture()
        analytic = fixture.env['account.analytic.line'].search([])[0]
        analytic.name = 'Hp Pinter Laser Black'
        journal = analytic.move_line_id
        text = "[Laser Printer] Laser Printer\nHP's A4 — Black & White"
        order.order_line = linked('sale.order.line', 901, name=text, product_id=journal.product_id,
                                  display_type=False, is_downpayment=False)
        journal._fields['sale_line_ids'] = True
        journal.sale_line_ids = order.order_line
        refresh = function('action_refresh', 'CostSummary')
        for _ in range(2):
            refresh(fixture)
            row = fixture.detail_rows[0]
            self.assertNotIn('dvz_product_description', row)
            self.assertEqual(row['dvz_cost_description_text'], text)
            self.assertEqual(row['description'], analytic.name)
            self.assertEqual((len(fixture.detail_rows), fixture.total_cost), (2, 500))

    def test_refresh_replaces_old_snapshots_and_is_idempotent(self):
        fixture, unused = self.fixture()
        refresh = function('action_refresh', 'CostSummary')
        refresh(fixture)
        first = [dict(row) for row in fixture.detail_rows]
        refresh(fixture)
        self.assertEqual(fixture.detail_rows, first)
        self.assertEqual(fixture.transaction_count, 2)
        self.assertEqual(fixture.total_cost, 500)
        self.assertEqual([row['row_number'] for row in first], [1, 2])
        self.assertEqual([row['amount'] for row in first], [600, -100])
        self.assertEqual([row['analytic_line_id'] for row in first], [1, 2])
        self.assertEqual(fixture.build_count, 2)
        self.assertEqual(fixture.last_write['product_line_ids'][0][0], 5)
        self.assertEqual(fixture.last_write['line_ids'][0][0], 5)

    def test_foreign_project_so_filter_rejected(self):
        fixture, order = self.fixture()
        fixture.sale_order_id = linked('sale.order', 999, name='Other project')
        with self.assertRaisesRegex(ValueError, 'confirmed order'):
            function('action_refresh', 'CostSummary')(fixture)
        self.assertEqual(fixture.detail_rows, [{'old': True}])


class OtherExpenseTests(unittest.TestCase):
    def fixture(self):
        fixture, first_order = RefreshTests().fixture()
        account, company = fixture.account_id, fixture.company_id
        products = {identifier: record('product.product', identifier,
                    type='service' if identifier in (8, 11) else 'consu') for identifier in (7, 8, 9, 10, 11, 12, 13)}
        def sale_line(identifier, product, **overrides):
            values = dict(product_id=product, display_type=False, is_downpayment=False,
                          company_id=company, qty_delivered=0, price_unit=999999)
            values.update(overrides)
            return record('sale.order.line', identifier, **values)
        first_order.name = 'SO001'
        first_order.order_line = Records('sale.order.line', [
            sale_line(71, products[7]), sale_line(81, products[8]),
            sale_line(121, products[12], display_type='line_section'),
            sale_line(131, products[13], is_downpayment=True),
        ])
        second_order = record('sale.order', 12, name='SO002', header_account=account,
                              company_id=company, currency_id=fixture.currency_id, amount_untaxed=1000,
                              date_order=datetime.date(2026, 6, 1), invoice_ids=Records('account.move'),
                              order_line=Records('sale.order.line', [sale_line(91, products[9])]))
        orders = Records('sale.order', [first_order, second_order])
        fixture.env['sale.order'] = SimpleNamespace(search=lambda *args, **kwargs: orders)
        partner = record('res.partner', 4)
        def analytic(identifier, product, amount, *, state='posted', account_type='expense',
                     move_type='in_invoice', project=None, line_company=None, linked=True, po=False):
            move = record('account.move', 100 + identifier, state=state, move_type=move_type,
                          partner_id=partner, payment_state='not_paid')
            purchase_line = record('purchase.order.line', 501, product_id=product,
                                   order_id=record('purchase.order', 50)) if po else False
            journal = record('account.move.line', 200 + identifier,
                             _fields={'purchase_line_id': object()}, move_id=move, product_id=product,
                             account_id=record('account.account', 10, account_type=account_type),
                             purchase_line_id=purchase_line) if linked else False
            return record('account.analytic.line', identifier,
                          _fields={'move_line_id': object(), 'product_uom_id': object()},
                          move_line_id=journal, amount=-amount, unit_amount=0,
                          product_uom_id=record('uom.uom', 1), date=datetime.date(2026, 8, 20),
                          name='Posted source %s' % identifier, account_id=project or account,
                          company_id=line_company or company)
        no_product = Records('product.product')
        analytics = [
            analytic(1, products[7], 100, account_type='expense_direct_cost'),
            analytic(2, products[8], 150, po=True),
            analytic(3, no_product, 75, move_type='entry'),
            analytic(4, products[10], 40),
            analytic(5, products[9], 200, account_type='expense_direct_cost'),
            analytic(6, products[8], -30, move_type='in_refund'),
            analytic(7, products[11], 50),
            analytic(8, products[8], 999, linked=False),
            analytic(9, products[8], 1000, account_type='income'),
            analytic(10, products[8], 500, state='draft'),
            analytic(11, products[8], 700, project=record('account.analytic.account', 88)),
            analytic(12, products[8], 800, line_company=record('res.company', 2)),
            analytic(13, products[7], 900, account_type='asset_current'),
            analytic(14, no_product, 25, move_type='entry'),
            analytic(15, products[12], 10), analytic(16, products[13], 20),
        ]
        analytics.append(analytics[1])
        fixture.analytic_domains = []
        def search(domain, **kwargs):
            fixture.analytic_domains.append(domain)
            ids = {field: value for field, operation, value in domain if operation == '='}
            return Records('account.analytic.line', [line for line in analytics
                           if line.account_id.id == ids['account_id'] and line.company_id.id == ids['company_id']])
        fixture.env['account.analytic.line'] = SimpleNamespace(search=search)
        fixture.env.ref = lambda xmlid: SimpleNamespace(id={
            'dvz_project_delivery_cost.actual_cost_other_expense_list': 901,
            'dvz_project_delivery_cost.actual_cost_source_form': 902,
        }[xmlid])
        fixture.sale_order_id = first_order
        fixture.so_products_only = True
        fixture._open_records = MethodType(function('_open_records', 'CostSummary'), fixture)
        fixture._other_expense_lines = MethodType(function('_other_expense_lines', 'CostSummary'), fixture)
        return fixture, first_order, second_order

    def refresh(self, fixture):
        function('action_refresh', 'CostSummary')(fixture)
        fixture.line_ids = Records('dvz.delivery.cost.summary.line', [
            record('dvz.delivery.cost.summary.line', 1000 + index, **{
                **values, 'analytic_line_id': record('account.analytic.line', values['analytic_line_id']),
            }) for index, values in enumerate(fixture.detail_rows, 1)
        ])
        function('_compute_other_expense_totals', 'CostSummary')([fixture])

    def test_services_and_other_project_costs_survive_legacy_filter(self):
        fixture, first_order, unused = self.fixture()
        self.refresh(fixture)
        rows = {row['analytic_line_id']: row for row in fixture.detail_rows}
        self.assertEqual(set(rows), {1, 2, 3, 4, 5, 6, 7, 14, 15, 16})
        self.assertEqual(fixture.total_cost, 640)
        self.assertEqual(fixture.direct_cost + fixture.indirect_cost, 640)
        self.assertEqual((rows[2]['amount'], rows[2]['quantity']), (150, 0))
        self.assertEqual(rows[2]['other_expense_reason'], 'service')
        self.assertEqual(rows[2]['category'], 'direct')
        self.assertEqual(rows[3]['other_expense_reason'], 'no_product')
        self.assertEqual(rows[4]['other_expense_reason'], 'other_product')
        self.assertEqual(rows[6]['amount'], -30)
        self.assertEqual(rows[14]['other_expense_reason'], 'no_product')
        self.assertEqual(first_order.order_line[1].qty_delivered, 0)
        self.assertNotIn(999999, [row['amount'] for row in rows.values()])
        self.assertEqual(len(rows), fixture.transaction_count)

    def test_switching_project_so_does_not_change_costs_or_classification(self):
        fixture, first_order, second_order = self.fixture()
        self.refresh(fixture)
        first = [(row['analytic_line_id'], row['amount'], row['other_expense_reason']) for row in fixture.detail_rows]
        before = (fixture.total_cost, fixture.other_expense_count, fixture.other_expense_total)
        fixture.sale_order_id = second_order
        self.refresh(fixture)
        self.assertEqual(first, [(row['analytic_line_id'], row['amount'], row['other_expense_reason']) for row in fixture.detail_rows])
        self.assertEqual(before, (fixture.total_cost, fixture.other_expense_count, fixture.other_expense_total))
        second_so_product = next(row for row in fixture.detail_rows if row['product_id'] == 9)
        self.assertFalse(second_so_product['is_other_expense'])

    def test_sections_and_downpayments_do_not_define_project_product_context(self):
        fixture, unused, unused_second = self.fixture()
        self.refresh(fixture)
        rows = {row['analytic_line_id']: row for row in fixture.detail_rows}
        self.assertEqual(rows[15]['other_expense_reason'], 'other_product')
        self.assertEqual(rows[16]['other_expense_reason'], 'other_product')

    def test_other_projects_companies_revenue_drafts_and_timesheets_stay_excluded(self):
        fixture, unused, unused_second = self.fixture()
        self.refresh(fixture)
        source_ids = {row['analytic_line_id'] for row in fixture.detail_rows}
        self.assertFalse(source_ids.intersection({8, 9, 10, 11, 12, 13}))
        self.assertEqual(fixture.analytic_domains[-1], [('account_id', '=', 77), ('company_id', '=', 1)])

    def test_other_expense_count_total_and_action_match_exact_sources_without_double_addition(self):
        fixture, unused, unused_second = self.fixture()
        self.refresh(fixture)
        action = function('action_other_expenses', 'CostSummary')(fixture)
        sources = fixture._other_expense_lines()
        self.assertEqual(fixture.other_expense_count, 8)
        self.assertEqual(fixture.other_expense_count, len(set(sources.mapped('analytic_line_id').ids)))
        self.assertEqual(fixture.other_expense_total, 340)
        self.assertEqual(action['domain'], [('id', 'in', sources.ids)])
        self.assertEqual(action['view_mode'], 'list,form')
        self.assertEqual(action['views'], [(901, 'list'), (902, 'form')])
        self.assertEqual(action['context'], NAMESPACE['_READ_ONLY_CONTEXT'])
        self.assertEqual(fixture.total_cost, 640)

    def test_zero_other_expenses_opens_an_empty_read_only_list(self):
        fixture, unused, unused_second = self.fixture()
        fixture.line_ids = Records('dvz.delivery.cost.summary.line')
        function('_compute_other_expense_totals', 'CostSummary')([fixture])
        action = function('action_other_expenses', 'CostSummary')(fixture)
        self.assertEqual((fixture.other_expense_count, fixture.other_expense_total), (0, 0))
        self.assertEqual(action['domain'], [('id', 'in', [])])
        self.assertEqual(action['view_mode'], 'list,form')

    def test_project_without_confirmed_sales_orders_still_has_posted_expenses(self):
        fixture, unused, unused_second = self.fixture()
        fixture.sale_order_id = Records('sale.order')
        fixture.env['sale.order'] = SimpleNamespace(search=lambda *args, **kwargs: Records('sale.order'))
        self.refresh(fixture)
        self.assertEqual(fixture.total_cost, 640)
        self.assertEqual(fixture.other_expense_count, 10)
        self.assertEqual(fixture.other_expense_total, 640)
        self.assertEqual(fixture.project_value, 0)


class DocumentCountTests(unittest.TestCase):
    def fixture(self, empty=False):
        purchase_a, purchase_b = record('purchase.order', 101), record('purchase.order', 102)
        for purchase in (purchase_a, purchase_b):
            purchase.currency_id = record('res.currency', 1, name='SAR', round=lambda price: round(price, 2))
            purchase.partner_id = record('res.partner', 8)
        def po_line(identifier, order, distribution, subtotal):
            return record('purchase.order.line', identifier, order_id=order,
                          product_id=record('product.product', 55), name='Controller\nLine %s' % identifier,
                          _fields={'product_uom_id': True}, product_uom_id=Unit(1),
                          product_qty=10, price_unit=subtotal / 10, price_subtotal=subtotal,
                          price_total=subtotal * 1.15, analytic_distribution=distribution)
        purchases = [
            po_line(81, purchase_a, {'77,5': 40, '177,5': 60}, 1000),
            po_line(82, purchase_a, {'177': 100}, 8000),
            po_line(83, purchase_a, {'77': 100}, 200),
            po_line(84, purchase_b, {'77': 25}, 600),
            po_line(85, purchase_b, {'77': 0, '88': 100}, 9000),
            po_line(86, purchase_b, False, 20000),
        ]
        def search(domain, order):
            self.assertIn(('order_id', 'in', [101, 102]), domain)
            self.assertIn(('company_id', '=', 1), domain)
            self.assertIn(('display_type', '=', False), domain)
            self.assertIn(('analytic_distribution', 'in', [fixture.account_id.id]), domain)
            return purchases
        model = 'dvz.delivery.cost.purchase.line'
        def create(values):
            rows = Records(model, [record(model, 1000 + len(fixture.created) + i, **vals)
                                   for i, vals in enumerate(values)])
            fixture.created.extend(rows)
            return rows
        class Environment(dict):
            def ref(self, xml_id):
                return SimpleNamespace(id={
                    'dvz_project_delivery_cost.project_purchase_line_list': 501,
                    'dvz_project_delivery_cost.project_purchase_line_search': 502,
                }[xml_id])
        env = Environment({'purchase.order.line': SimpleNamespace(search=search),
                           model: SimpleNamespace(create=create, browse=lambda ids: Records(model))})
        bill_a = record('account.move', 201, move_type='in_invoice')
        refund = record('account.move', 202, move_type='in_refund')
        bill_b = record('account.move', 203, move_type='in_invoice')
        journal = record('account.move', 204, move_type='entry')
        customer = record('account.move', 205, move_type='out_invoice')
        lines = [
            record('dvz.delivery.cost.summary.line', 1, purchase_id=purchase_a, move_id=bill_a),
            record('dvz.delivery.cost.summary.line', 2, purchase_id=purchase_a, move_id=bill_a),
            record('dvz.delivery.cost.summary.line', 3, purchase_id=purchase_a, move_id=refund),
            record('dvz.delivery.cost.summary.line', 4, purchase_id=purchase_b, move_id=bill_b),
            record('dvz.delivery.cost.summary.line', 5, purchase_id=False, move_id=journal),
            record('dvz.delivery.cost.summary.line', 6, purchase_id=False, move_id=customer),
        ]
        for entry in lines:
            entry.product_id = entry.journal_item_id = False
        fixture = SimpleNamespace(
            ensure_one=lambda: None, currency_id=purchase_a.currency_id, po_lines=purchases,
            _scope_sale_lines=lambda: Records('sale.order.line'),
            order_ids=Records('sale.order', [] if empty else [record('sale.order', 11), record('sale.order', 12)]),
            invoice_ids=Records('account.move', [] if empty else [
                record('account.move', 501, move_type='out_invoice'),
                record('account.move', 502, move_type='out_refund'),
            ]),
            line_ids=Records('dvz.delivery.cost.summary.line', [] if empty else lines),
            env=env, id=4, created=[], company_id=record('res.company', 1),
            account_id=record('account.analytic.account', 77, display_name='Project A'),
        )
        fixture._open_records = MethodType(function('_open_records', 'CostSummary'), fixture)
        fixture._project_purchase_lines = MethodType(function('_project_purchase_lines', 'CostSummary'), fixture)
        return fixture

    def test_unique_document_counts_match_the_exact_existing_action_domains(self):
        fixture = self.fixture()
        function('_compute_document_counts', 'CostSummary')([fixture])
        expected = {'sale_order_count': 2, 'purchase_order_count': 2,
                    'vendor_bill_count': 3, 'customer_invoice_count': 2}
        action_names = {'sale_order_count': 'action_orders', 'purchase_order_count': 'action_purchases',
                        'vendor_bill_count': 'action_bills', 'customer_invoice_count': 'action_invoices'}
        for field, value in expected.items():
            with self.subTest(field=field):
                self.assertEqual(getattr(fixture, field), value)
                action = function(action_names[field], 'CostSummary')(fixture)
                ids = set(action['domain'][0][2])
                if field == 'purchase_order_count':
                    ids = {row.purchase_id for row in fixture.created if row.id in ids}
                self.assertEqual(getattr(fixture, field), len(ids))
        bills = function('action_bills', 'CostSummary')(fixture)
        self.assertEqual(bills['domain'], [('id', 'in', [201, 202, 203])])
        self.assertNotEqual(fixture.purchase_order_count, len(fixture.line_ids))

    def test_purchase_tile_allocates_exact_lines_and_isolates_reopened_views(self):
        fixture = self.fixture()
        click = function('action_purchases', 'CostSummary')
        first = click(fixture)
        self.assertEqual(first['res_model'], 'dvz.delivery.cost.purchase.line')
        self.assertEqual(first['views'], [(501, 'list')])
        self.assertEqual(first['context']['search_default_group_purchase'], 1)
        self.assertFalse(any(first['context'][key] for key in ('create', 'edit', 'delete')))
        self.assertEqual([row.po_line_id for row in fixture.created], [81, 83, 84])
        self.assertEqual([row.amount_untaxed for row in fixture.created], [400, 200, 150])
        function('_compute_document_counts', 'CostSummary')([fixture])
        self.assertEqual(fixture.project_po_cost, 750)
        self.assertEqual(fixture.project_po_cost, sum(row.amount_untaxed for row in fixture.created))
        self.assertFalse(any(hasattr(row, 'amount_total') or hasattr(row, 'unit_price') for row in fixture.created))
        self.assertEqual([row.project_qty for row in fixture.created], [4, 10, 2.5])
        self.assertEqual(fixture.created[0].product_id, 55)
        self.assertEqual(fixture.created[0].description, 'Controller\nLine 81')
        second = click(fixture)
        self.assertEqual(len(second['domain'][0][2]), 3)
        self.assertTrue(set(first['domain'][0][2]).isdisjoint(second['domain'][0][2]))

    def test_only_80_of_8000_is_shown_for_either_a_matching_line_or_a_share(self):
        for split in (False, True):
            fixture = self.fixture()
            paths = fixture.po_lines
            del paths[2:]
            paths[0].price_subtotal = 8000 if split else 80
            paths[0].analytic_distribution = {'77,5': 1, '177,5': 99} if split else {'77': 100}
            paths[1].price_subtotal = 0 if split else 7920
            self.assertEqual(sum(p.price_subtotal for p in paths), 8000)
            function('_compute_document_counts', 'CostSummary')([fixture])
            self.assertEqual((fixture.purchase_order_count, fixture.project_po_cost), (1, 80))
            function('action_purchases', 'CostSummary')(fixture)
            self.assertEqual([row.amount_untaxed for row in fixture.created], [80])
            self.assertEqual([row.po_line_id for row in fixture.created], [81])

    def test_project_cost_combines_currencies_using_report_rates(self):
        fixture = self.fixture()
        fixture.po_lines[3].order_id.currency_id = record('res.currency', 2, name='USD')
        function('_compute_document_counts', 'CostSummary')([fixture])
        self.assertEqual(fixture.project_po_cost, 600 + 150 * 3.75)
        function('action_purchases', 'CostSummary')(fixture)
        self.assertEqual(sum(line.amount_untaxed for line in fixture.created), fixture.project_po_cost)
        self.assertEqual({line.currency_id for line in fixture.created}, {1})

    def test_purchase_tile_omits_orders_without_a_matching_line(self):
        fixture = self.fixture()
        for account, orders, line_ids in ((177, 1, [81, 82]), (7, 0, [])):
            fixture.account_id.id = account
            function('_compute_document_counts', 'CostSummary')([fixture])
            action = function('action_purchases', 'CostSummary')(fixture)
            self.assertEqual(fixture.purchase_order_count, orders)
            self.assertEqual([row.po_line_id for row in fixture.created if row.id in action['domain'][0][2]], line_ids)
            self.assertEqual(fixture.vendor_bill_count, 3)

    def test_empty_documents_report_zero_counts_and_empty_action_domains(self):
        fixture = self.fixture(empty=True)
        function('_compute_document_counts', 'CostSummary')([fixture])
        for field, action_name in (
            ('sale_order_count', 'action_orders'), ('purchase_order_count', 'action_purchases'),
            ('vendor_bill_count', 'action_bills'), ('customer_invoice_count', 'action_invoices'),
        ):
            self.assertEqual(getattr(fixture, field), 0)
            self.assertEqual(function(action_name, 'CostSummary')(fixture)['domain'], [('id', 'in', [])])


class ExportTests(unittest.TestCase):
    def fixture(self):
        empty = Records('account.account')
        partner = linked('res.partner', 1, display_name='Supplier')
        purchase = linked('purchase.order', 7, name='P01016')
        move = linked('account.move', 5, name='BILL/5')
        details = []
        for identifier, amount, quantity in ((1, 600, 6), (2, -100, -1)):
            details.append(record('dvz.delivery.cost.summary.line', identifier,
                row_number=identifier, date=datetime.date(2026, 8, 20), category='direct',
                description='=SUM(1,1)', partner_id=partner, dvz_product_code='IQ5-IO-4UIO',
                product_name='Module', dvz_product_description='Four point module',
                so_delivered_qty=3, so_uom_id=SimpleNamespace(name='Units'),
                po_ordered_qty=16, po_received_qty=8, po_uom_id=SimpleNamespace(name='Units'),
                po_project_percent=80, po_full_ordered_qty=20, po_full_received_qty=10,
                quantity=quantity, uom_id=SimpleNamespace(name='Units'), unit_cost=100,
                purchase_id=purchase, po_line_id=linked('purchase.order.line', 81),
                cost_source='po', move_id=move, journal_item_id=linked('account.move.line', 200 + identifier),
                analytic_line_id=linked('account.analytic.line', 100 + identifier),
                expense_account_id=linked('account.account', 10, display_name='Direct expense'),
                payment_status='not_paid', amount=amount,
                is_other_expense=identifier == 2, other_expense_reason='service' if identifier == 2 else False,
                stock_qty=-8 if identifier == 1 else 0, stock_quantity_valid=identifier == 1,
                stock_uom_id=SimpleNamespace(name='Units'),
                so_delivered_amount=300, so_delivered_amount_valid=True,
                po_ordered_amount=1600, po_ordered_amount_valid=True,
                stock_amount=-800 if identifier == 1 else 0, stock_amount_valid=identifier == 1,
                po_received_amount=800, po_received_amount_valid=True,
            ))
        details = Records('dvz.delivery.cost.summary.line', details)
        product = record('dvz.delivery.cost.product.line', 1,
            row_number=1, date=datetime.date(2026, 8, 20), category='direct', description='Module cost',
            dvz_product_code='IQ5-IO-4UIO', product_name='Module', dvz_product_description='SO Module text', expense_account_id=empty,
            so_delivered_qty=3, so_quantity_valid=True, po_ordered_qty=16, po_ordered_quantity_valid=True,
            po_received_qty=8, po_received_quantity_valid=True, uom_id=SimpleNamespace(name='Units'),
            po_full_ordered_qty=20, po_full_ordered_quantity_valid=True,
            po_full_received_qty=10, po_full_received_quantity_valid=True,
            quantity=5, unit_cost=100, amount=500, direct_cost=500, indirect_cost=0,
            partner_ids=partner, purchase_ids=purchase, move_ids=move, source_count=2,
            source_line_ids=details, quantity_warning='', accounting_quantity_valid=True, unit_cost_available=True,
            stock_qty=-8, stock_quantity_valid=True, so_delivered_amount=300, so_delivered_amount_valid=True,
            po_ordered_amount=1600, po_ordered_amount_valid=True, stock_amount=-800, stock_amount_valid=True,
            po_received_amount=800, po_received_amount_valid=True, receipt_stock_qty=5, receipt_stock_qty_valid=True,
        )
        report = {'so_ordered_qty': 6, 'so_delivered_qty': 3, 'so_to_deliver_qty': 3,
                  'po_ordered_qty': 16, 'po_received_qty': 8, 'po_to_receive_qty': 8,
                  'qty_to_order': -10, 'stock_qty': 0, 'unit_cost': 110,
                  'po_ordered_amount': 1760, 'so_delivered_amount': 330, 'stock_amount': 0}
        for key, value in report.items():
            setattr(product, 'report_' + key, value)
            setattr(product, 'report_' + key + '_valid', True)
        product.report_stock_rate = 90
        product.report_warning = ''
        product.report_purchase_ids = purchase
        refund = record('account.move', 9, move_type='out_refund', name='RINV/9',
                        invoice_date=datetime.date(2026, 8, 20), currency_id=SimpleNamespace(name='SAR'),
                        amount_untaxed=100, amount_residual=115)
        env = {
            'dvz.delivery.cost.product.line': SimpleNamespace(_fields={'category': SimpleNamespace(selection=[('direct', 'Direct Cost')])}),
            'dvz.delivery.cost.summary.line': SimpleNamespace(_fields={
                'category': SimpleNamespace(selection=[('direct', 'Direct Cost')]),
                'cost_source': SimpleNamespace(selection=[('po', 'PO-linked Bill')]),
                'other_expense_reason': SimpleNamespace(selection=[('service', 'Service product'),
                    ('no_product', 'No product / project expense'), ('other_product', 'Product outside project SOs')]),
            }),
        }
        fixture = SimpleNamespace(
            ensure_one=lambda: None, action_refresh=lambda: None, env=env,
            product_line_ids=Records('dvz.delivery.cost.product.line', [product]), line_ids=details,
            currency_id=SimpleNamespace(name='SAR'), total_cost=500, direct_cost=500, indirect_cost=0,
            name='Project Costing', project_value=2000, profit=1500, margin=75, invoiced=-100,
            outstanding=-115, product_count=1, product_group_count=1, transaction_count=2,
            sale_order_count=2, purchase_order_count=1, vendor_bill_count=1, customer_invoice_count=1,
            other_expense_count=1, other_expense_total=-100,
            sale_order_id=Records('sale.order'), note='Scope', invoice_ids=Records('account.move', [refund]),
            _name='dvz.delivery.cost.summary', id=1,
        )
        fixture.write = lambda values: fixture.__dict__.update(values)
        fixture._other_expense_lines = MethodType(function('_other_expense_lines', 'CostSummary'), fixture)
        return fixture

    def test_export_default_summary_complete_details_signed_totals_and_hidden_columns(self):
        fixture = self.fixture()
        function('action_export', 'CostSummary')(fixture)
        book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(fixture.export_file)), data_only=False)
        self.assertEqual(book.sheetnames, ['Product Summary', 'Cost Details', 'Other Expenses', 'Summary', 'Customer Invoices'])
        products, details = book['Product Summary'], book['Cost Details']
        self.assertEqual(products['H1'].value, 'SALE MODULE')
        self.assertEqual(products['L1'].value, 'PURCHASE MODULE')
        self.assertEqual((products['A2'].value, products['D2'].value, products['E2'].value, products['F2'].value),
                         ('No.', 'Product Code', 'Description', 'Description'))
        self.assertEqual((products['H2'].value, products['I2'].value, products['J2'].value),
                         ('Sale Order Qty ', 'SO Delivered Qty', 'SO Qty to be delivered'))
        self.assertEqual((products['L2'].value, products['M2'].value, products['N2'].value, products['O2'].value),
                         ('Purchase Order Qty', 'PO Received Qty ', 'PO Qty to be Received', 'Qty to be Ordered'))
        self.assertEqual(products['Q2'].value, 'Qty Released/\nUsed from Stock')
        self.assertEqual(products['S2'].value, 'Unit Cost\nIn SR')
        self.assertEqual(products['T2'].value, 'Total Cost\nIn SR\n(Purchased)')
        self.assertEqual((products['I3'].value, products['L3'].value, products['M3'].value), (3, 16, 8))
        self.assertEqual(products['N3'].value, '=L3-M3')
        self.assertEqual(products['Q3'].value, 0)
        self.assertEqual(products['S3'].value, 110)
        self.assertIn('"SR "', products['S3'].number_format)
        self.assertEqual(products['F3'].value, 'SO Module text')
        self.assertEqual(details['H2'].value, 'Four point module')
        self.assertFalse(details.column_dimensions['H'].hidden)
        self.assertEqual(book['Customer Invoices']['C2'].value, 'SR')
        self.assertEqual(book['Summary']['B2'].value, 'SR')
        for letter in ('B','C','E','X','Y','Z','AA','AB','AG','AH','AI','AJ','AK','AL','AM'):
            from openpyxl.utils import column_index_from_string
            index = column_index_from_string(letter)
            self.assertTrue(any(dim.hidden and dim.min <= index <= dim.max for dim in products.column_dimensions.values()), letter)
        self.assertEqual(products['T3'].value, '=L3*S3')
        self.assertEqual(products['U3'].value, '=I3*S3')
        self.assertEqual(products['V3'].value, '=Q3*90')
        self.assertEqual(products['Z3'].value, 500)
        self.assertEqual(products['AA3'].value, 500)
        self.assertEqual(products['AF3'].value, 500)
        self.assertEqual((details['K1'].value, details['L1'].value), ('Purchased Qty', 'Project Received Qty'))
        self.assertEqual((details['Y2'].value, details['Y3'].value), (600, -100))
        self.assertEqual(details['D2'].value, '=SUM(1,1)')
        self.assertEqual((book['Customer Invoices']['D2'].value, book['Customer Invoices']['E2'].value), (-100, -115))
        expenses = book['Other Expenses']
        self.assertEqual((expenses['L2'].value, expenses['M2'].value, expenses['O2'].value), (202, 102, -100))
        self.assertEqual(expenses['C2'].value, 'Service product')
        metrics = {row[0]: row[1] for row in book['Summary'].iter_rows(values_only=True)}
        self.assertEqual(metrics['Other Expenses (included in Total Cost)'], -100)

    def test_bracketed_multiline_description_survives_excel_export(self):
        fixture = self.fixture()
        text = "[Laser Printer] Laser Printer\nHP's A4 — Black & White"
        fixture.product_line_ids[0].dvz_product_description = text
        fixture.line_ids[0].dvz_product_description = text
        function('action_export', 'CostSummary')(fixture)
        book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(fixture.export_file)))
        self.assertEqual(book['Product Summary']['F3'].value, text)
        self.assertEqual(book['Cost Details']['H2'].value, text)

    def test_unavailable_quantities_and_unit_cost_export_as_blank(self):
        fixture = self.fixture()
        product = fixture.product_line_ids[0]
        for name in ('so_ordered_qty','so_delivered_qty','so_to_deliver_qty','po_ordered_qty',
                     'po_received_qty','po_to_receive_qty','qty_to_order','stock_qty',
                     'unit_cost','po_ordered_amount','so_delivered_amount','stock_amount'):
            setattr(product, 'report_' + name + '_valid', False)
        product.accounting_quantity_valid = False
        product.unit_cost_available = False
        product.so_quantity_valid = False
        product.po_ordered_quantity_valid = False
        product.po_received_quantity_valid = False
        product.po_full_ordered_quantity_valid = False
        product.po_full_received_quantity_valid = False
        product.stock_quantity_valid = False
        product.so_delivered_amount_valid = False
        product.po_ordered_amount_valid = False
        product.stock_amount_valid = False
        function('action_export', 'CostSummary')(fixture)
        sheet = openpyxl.load_workbook(io.BytesIO(base64.b64decode(fixture.export_file))).active
        self.assertTrue(all(sheet[cell].value is None for cell in ('I3', 'J3', 'L3', 'M3', 'N3', 'Q3', 'S3', 'T3', 'U3', 'V3', 'Y3', 'AL3', 'AM3')))
        self.assertEqual(sheet['Z3'].value, 500)
        self.assertEqual(sheet['Z4'].value, 500)
        self.assertEqual(sheet['AG3'].value, 2)


class DescriptionStorageTests(unittest.TestCase):
    def test_both_snapshot_models_avoid_writes_to_legacy_json_column(self):
        for model in ('CostSummaryLine', 'CostProductLine'):
            cls = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == model)
            declarations = {n.targets[0].id: n.value for n in cls.body if isinstance(n, ast.Assign)}
            storage = declarations['dvz_cost_description_text']
            alias = declarations['dvz_product_description']
            self.assertEqual((storage.func.attr, alias.func.attr), ('Text', 'Text'))
            options = {arg.arg: ast.literal_eval(arg.value) for arg in storage.keywords}
            self.assertTrue(options['store'])
            self.assertFalse(options['translate'])
            options = {arg.arg: ast.literal_eval(arg.value) for arg in alias.keywords}
            self.assertEqual(options['related'], 'dvz_cost_description_text')
            self.assertFalse(options['store'])
            self.assertTrue(options['readonly'])


class SaleDescriptionTests(unittest.TestCase):
    def setUp(self):
        self.product = record('product.product', 17, name='DDC Panel', default_code='DDC-17')
        def sale(i, text, section=False, down=False):
            return record('sale.order.line', i, product_id=self.product, name=text, display_type=section, is_downpayment=down)
        self.a = sale(11, 'DDC panel\nGround floor')
        self.b = sale(12, 'DDC panel\nLevel 1')
        self.sales = DESCRIPTIONS.SaleDescriptions([self.a, self.b, sale(13, 'Header', True),
                                                 sale(14, 'Deposit', False, True), self.b])
        self.analytic = record('account.analytic.line', 23, name='Expense label')
        self.journal = record('account.move.line', 48, product_id=False, name='Bill entry',
                              move_id=record('account.move', 79), account_id=record('account.account', 4,
                              name='Cost of Goods Sold in Trading'), _fields={'sale_line_ids': True},
                              sale_line_ids=Records('sale.order.line', [self.b]))

    def test_no_product_uses_exact_so_link_without_changing_posting(self):
        product, description = self.sales.resolve(self.analytic, self.journal)
        self.assertEqual((product, description), (self.product, self.b.name))
        self.assertFalse(self.journal.product_id)
        self.assertEqual(self.sales.for_product(17), self.a.name + '\n' + self.b.name)

    def test_unlinked_account_uses_label_never_first_sale(self):
        self.journal.sale_line_ids.clear()
        self.assertEqual(self.sales.resolve(self.analytic, self.journal)[1], 'Bill entry')
        self.journal.name = self.journal.account_id.name
        self.assertEqual(self.sales.resolve(self.analytic, self.journal)[1], 'Expense label')
        self.journal.product_id = self.product
        self.assertEqual(self.sales.resolve(self.analytic, self.journal)[1], 'Expense label')
        self.assertEqual(DESCRIPTIONS.SaleDescriptions([self.a]).resolve(self.analytic, self.journal)[1], self.a.name)

    def test_explicit_other_order_does_not_borrow_scoped_description(self):
        self.journal.product_id = self.product
        self.assertEqual(DESCRIPTIONS.SaleDescriptions([self.a]).resolve(self.analytic, self.journal)[1], 'Bill entry')

    def test_cogs_origin_and_stock_and_purchase_relations(self):
        self.journal.sale_line_ids.clear()
        for name in ('cogs_origin_id', 'stock_move_id', 'purchase_line_id'):
            linked = record('stock.move', 38, product_id=self.product, _fields={'sale_line_id': True}, sale_line_id=self.a)
            self.journal._fields = {name:True}
            setattr(self.journal, name, linked)
            po = linked if name == 'purchase_line_id' else False
            self.assertEqual(self.sales.resolve(self.analytic, self.journal, po)[1], self.a.name)

    def test_cogs_origin_product_without_sale_link(self):
        self.journal._fields = {'cogs_origin_id': True}
        self.journal.cogs_origin_id = record('account.move.line', 25, product_id=self.product)
        sales = DESCRIPTIONS.SaleDescriptions([self.a])
        self.assertEqual(sales.resolve(self.analytic, self.journal), (self.product, self.a.name))

    def test_purchase_description_respects_exact_link_and_ambiguity(self):
        po = record('purchase.order.line', 88, product_id=self.product, name='PO text',
                    _fields={'sale_line_id': True}, sale_line_id=self.b)
        self.assertEqual(self.sales.for_purchase(po), self.b.name)
        po.sale_line_id = False
        self.assertEqual(self.sales.for_purchase(po), 'PO text')
        self.assertEqual(DESCRIPTIONS.SaleDescriptions([self.a]).for_purchase(po), self.a.name)

    def test_currency_label_does_not_change_conversion(self):
        label = function('_currency_label')
        self.assertEqual((label('SAR'), label('EUR'), label(False)), ('SR','EUR',''))
        self.assertEqual(function('_report_rate')(100, 2, 'SAR'), 50)


class MarkedProductSummaryTests(unittest.TestCase):
    def test_stock_balance_open_locked_used_and_no_order(self):
        balance = function('_report_stock_balance')
        self.assertEqual(balance(10, 4, False), 0)
        self.assertEqual(balance(10, 4, True), 6)
        self.assertEqual(balance(4, 10, False), -6)
        self.assertEqual(balance(4, 10, True), -6)
        self.assertIsNone(balance(None, 4, False))

    def test_actual_report_refresh_uses_delivery_notes_po_share_and_locked_stock(self):
        unit = Unit(1)
        product = record('product.product', 7, type='consu', uom_id=unit)
        company = record('res.company', 1)
        account = record('account.analytic.account', 77)
        order = record('sale.order', 5, locked=False)
        sales = Records('sale.order.line', [
            record('sale.order.line', 6, product_id=product, product_uom_qty=12,
                   qty_delivered=99, product_uom_id=unit, _fields={'product_uom_id': True})
        ])
        # Same product, two confirmed PO lines, different project shares/currencies.
        po1 = record('purchase.order', 8, currency_id=SimpleNamespace(name='USD'))
        po2 = record('purchase.order', 9, currency_id=SimpleNamespace(name='SAR'))
        purchases = Records('purchase.order.line', [
            record('purchase.order.line', 81, product_id=product, product_qty=10, qty_received=8,
                   price_subtotal=100, order_id=po1, analytic_distribution={'77': 50},
                   product_uom_id=unit, _fields={'product_uom_id': True}),
            record('purchase.order.line', 82, product_id=product, product_qty=5, qty_received=4,
                   price_subtotal=100, order_id=po2, analytic_distribution={'77': 100},
                   product_uom_id=unit, _fields={'product_uom_id': True}),
        ])
        internal, customer = SimpleNamespace(usage='internal'), SimpleNamespace(usage='customer')
        moves = Records('stock.move', [
            record('stock.move', 91, product_id=product, quantity=8, location_id=internal,
                   location_dest_id=customer, product_uom=unit, _fields={'product_uom': True}),
            record('stock.move', 92, product_id=product, quantity=2, location_id=customer,
                   location_dest_id=internal, product_uom=unit, _fields={'product_uom': True}),
        ])
        report = record('dvz.delivery.cost.product.line', 10, product_id=product, amount=1234,
                        stock_qty=88, unit_cost=99)
        report.write = lambda values: report.__dict__.update(values)
        fixture = SimpleNamespace(ensure_one=lambda: None,
            product_line_ids=Records('dvz.delivery.cost.product.line', [report]),
            sale_order_id=Records('sale.order', [order]), order_ids=Records('sale.order', [order]),
            company_id=company, account_id=account, currency_id=SimpleNamespace(name='SAR'),
            _scope_sale_lines=lambda: sales, _report_latest_stock_rate=lambda product: 42,
            env={'purchase.order.line': SimpleNamespace(search=lambda domain: purchases),
                 'stock.move': SimpleNamespace(search=lambda domain: moves)})
        refresh = function('_refresh_product_report_values', 'CostSummary')
        refresh(fixture)
        self.assertEqual((report.report_so_ordered_qty, report.report_so_delivered_qty), (12, 6))
        self.assertEqual((report.report_po_ordered_qty, report.report_po_received_qty), (10, 8))
        self.assertEqual((report.report_so_to_deliver_qty, report.report_po_to_receive_qty, report.report_qty_to_order), (6, 2, 2))
        self.assertAlmostEqual(report.report_unit_cost, 28.75)
        self.assertAlmostEqual(report.report_po_ordered_amount, 287.5)
        self.assertAlmostEqual(report.report_so_delivered_amount, 172.5)
        self.assertEqual(report.report_stock_qty, 0)
        order.locked = True
        refresh(fixture)
        self.assertEqual(report.report_stock_qty, 4)
        self.assertEqual(report.report_stock_amount, 168)
        order.locked = False
        moves[0].quantity = 15
        refresh(fixture)
        self.assertEqual(report.report_stock_qty, -3)
        self.assertEqual(report.report_stock_amount, -126)
        self.assertEqual((report.amount, report.unit_cost, report.stock_qty), (1234, 99, 88))

    def test_latest_inward_or_bill_rate_uses_newest_priced_document(self):
        unit = Unit(1)
        product = record('product.product', 7, uom_id=unit)
        purchase = record('purchase.order', 8, currency_id=SimpleNamespace(name='USD'))
        po = record('purchase.order.line', 9, product_qty=10, price_subtotal=200,
                    order_id=purchase, product_uom_id=unit, _fields={'product_uom_id': True})
        receipt = Records('stock.move', [record('stock.move', 10,
                            date=datetime.date(2026, 12, 10), purchase_line_id=po)])
        bill = Records('account.move.line', [record('account.move.line', 11,
            date=datetime.date(2026, 12, 11), quantity=4, price_subtotal=120,
            currency_id=SimpleNamespace(name='EUR'), product_uom_id=unit,
            _fields={'product_uom_id': True})])
        fixture = SimpleNamespace(company_id=record('res.company', 1), env={
            'stock.move': SimpleNamespace(search=lambda *a, **kw: receipt[0]),
            'account.move.line': SimpleNamespace(search=lambda *a, **kw: bill[0])})
        latest = function('_report_latest_stock_rate', 'CostSummary')
        self.assertAlmostEqual(latest(fixture, product), 121.5)
        bill[0].date = datetime.date(2026, 12, 9)
        self.assertAlmostEqual(latest(fixture, product), 75.0)

    def test_fixed_sar_rates_and_unknown_currency(self):
        rate = function('_report_rate')
        for currency, expected in [('SAR', 1), ('USD', 3.75), ('EUR', 4.05), ('AED', 1.02), ('GBP', 4.75)]:
            self.assertAlmostEqual(rate(100, 10, currency), 10 * expected)
        self.assertIsNone(rate(100, 10, 'JPY'))
        self.assertIsNone(rate(100, 0, 'USD'))

if __name__ == '__main__':
    unittest.main()
