"""Execute real backend methods against small read-only record fixtures.

These tests cover routing, unit conversion, refresh replacement commands and
XLSX content without claiming to exercise Odoo's registry/database lifecycle.
Run: python -m unittest discover -s tests -v
"""
import ast
import base64
import datetime
import io
from math import fsum
from pathlib import Path
from types import MethodType, SimpleNamespace
import unittest

import openpyxl
import xlsxwriter

from test_cost_aggregation import AGG


SOURCE = Path(__file__).resolve().parents[1] / 'models' / 'cost_summary.py'
TREE = ast.parse(SOURCE.read_text())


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
    'base64': base64, 'io': io, 'fsum': fsum, 'xlsxwriter': xlsxwriter,
    '_': lambda text: text, 'UserError': ValueError,
    'fields': SimpleNamespace(Command=Command, Date=SimpleNamespace(to_date=lambda value: value)),
    '_READ_ONLY_CONTEXT': {'create': False, 'edit': False, 'delete': False},
    'aggregate_cost_rows': AGG.aggregate_cost_rows, 'unique_cost_rows': AGG.unique_cost_rows,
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


for helper in ('_source_action', '_line_uom', '_normalized_quantity'):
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
        if not values and name in ('purchase_id', 'po_line_id', 'analytic_line_id', 'journal_item_id', 'move_id', 'order_line', 'invoice_ids'):
            model = {'purchase_id': 'purchase.order', 'po_line_id': 'purchase.order.line',
                     'analytic_line_id': 'account.analytic.line', 'journal_item_id': 'account.move.line',
                     'move_id': 'account.move', 'order_line': 'sale.order.line', 'invoice_ids': 'account.move'}[name]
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
        product = record('product.product', 7)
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
        return fixture, order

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
                po_ordered_qty=10, po_received_qty=6, po_uom_id=SimpleNamespace(name='Units'),
                quantity=quantity, uom_id=SimpleNamespace(name='Units'), unit_cost=100,
                purchase_id=purchase, po_line_id=linked('purchase.order.line', 81),
                cost_source='po', move_id=move, journal_item_id=linked('account.move.line', 200 + identifier),
                analytic_line_id=linked('account.analytic.line', 100 + identifier),
                expense_account_id=linked('account.account', 10, display_name='Direct expense'),
                payment_status='not_paid', amount=amount,
            ))
        details = Records('dvz.delivery.cost.summary.line', details)
        product = record('dvz.delivery.cost.product.line', 1,
            row_number=1, date=datetime.date(2026, 8, 20), category='direct', description='Module cost',
            dvz_product_code='IQ5-IO-4UIO', product_name='Module', expense_account_id=empty,
            so_delivered_qty=3, so_quantity_valid=True, po_ordered_qty=10, po_ordered_quantity_valid=True,
            po_received_qty=6, po_received_quantity_valid=True, uom_id=SimpleNamespace(name='Units'),
            quantity=5, unit_cost=100, amount=500, direct_cost=500, indirect_cost=0,
            partner_ids=partner, purchase_ids=purchase, move_ids=move, source_count=2,
            source_line_ids=details, quantity_warning='', accounting_quantity_valid=True, unit_cost_available=True,
        )
        refund = record('account.move', 9, move_type='out_refund', name='RINV/9',
                        invoice_date=datetime.date(2026, 8, 20), currency_id=SimpleNamespace(name='SAR'),
                        amount_untaxed=100, amount_residual=115)
        env = {
            'dvz.delivery.cost.product.line': SimpleNamespace(_fields={'category': SimpleNamespace(selection=[('direct', 'Direct Cost')])}),
            'dvz.delivery.cost.summary.line': SimpleNamespace(_fields={
                'category': SimpleNamespace(selection=[('direct', 'Direct Cost')]),
                'cost_source': SimpleNamespace(selection=[('po', 'PO-linked Bill')]),
            }),
        }
        fixture = SimpleNamespace(
            ensure_one=lambda: None, action_refresh=lambda: None, env=env,
            product_line_ids=Records('dvz.delivery.cost.product.line', [product]), line_ids=details,
            currency_id=SimpleNamespace(name='SAR'), total_cost=500, direct_cost=500, indirect_cost=0,
            name='Project Costing', project_value=2000, profit=1500, margin=75, invoiced=-100,
            outstanding=-115, product_count=1, product_group_count=1, transaction_count=2,
            sale_order_id=Records('sale.order'), note='Scope', invoice_ids=Records('account.move', [refund]),
            _name='dvz.delivery.cost.summary', id=1,
        )
        fixture.write = lambda values: fixture.__dict__.update(values)
        return fixture

    def test_export_default_summary_complete_details_signed_totals_and_hidden_columns(self):
        fixture = self.fixture()
        function('action_export', 'CostSummary')(fixture)
        book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(fixture.export_file)), data_only=False)
        self.assertEqual(book.active.title, 'Product Summary')
        self.assertEqual(book.sheetnames, ['Product Summary', 'Cost Details', 'Summary', 'Customer Invoices'])
        products, details = book['Product Summary'], book['Cost Details']
        self.assertEqual((products['E1'].value, products['F1'].value), ('Product Code', 'Product'))
        self.assertEqual((details['F1'].value, details['G1'].value), ('Product Code', 'Product'))
        self.assertTrue(all(products.column_dimensions[column].hidden for column in ('B', 'D', 'E')))
        self.assertTrue(all(details.column_dimensions[column].hidden for column in ('B', 'D', 'F', 'H')))
        self.assertEqual(products['N2'].value, 500)
        self.assertEqual(details['Y2'].value + details['Y3'].value, 500)
        self.assertEqual((details['Y2'].value, details['Y3'].value), (600, -100))
        self.assertEqual(details['D2'].data_type, 's')
        self.assertEqual(details['D2'].value, '=SUM(1,1)')
        self.assertEqual(book['Customer Invoices']['D2'].value, -100)
        self.assertEqual(book['Customer Invoices']['E2'].value, -115)
        self.assertEqual(details['A2'].value, 1)
        self.assertEqual(details['A3'].value, 2)

    def test_unavailable_quantities_and_unit_cost_export_as_blank(self):
        fixture = self.fixture()
        product = fixture.product_line_ids[0]
        product.accounting_quantity_valid = False
        product.unit_cost_available = False
        product.so_quantity_valid = False
        product.po_ordered_quantity_valid = False
        product.po_received_quantity_valid = False
        function('action_export', 'CostSummary')(fixture)
        sheet = openpyxl.load_workbook(io.BytesIO(base64.b64decode(fixture.export_file))).active
        self.assertTrue(all(sheet[cell].value is None for cell in ('H2', 'I2', 'J2', 'L2', 'M2')))
        self.assertEqual(sheet['N2'].value, 500)


if __name__ == '__main__':
    unittest.main()
