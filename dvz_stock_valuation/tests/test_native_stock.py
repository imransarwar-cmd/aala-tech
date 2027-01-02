from lxml import etree
from unittest.mock import patch
from odoo import fields
from odoo.tools import float_round
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestNativeStockValuation(TransactionCase):
    def setUp(self):
        super().setUp()
        self.Product = self.env['product.product']
        self.departments = self.env['dvz.product.department'].create([
            {'name': 'QA Valuation A'}, {'name': 'QA Valuation B'}])
        self.categories = self.env['product.category'].create([
            {'name': 'QA Standard', 'property_cost_method': 'standard'},
            {'name': 'QA AVCO', 'property_cost_method': 'average'}])
        self.products = self.Product.create([
            {'name': 'Valuation QA %s' % n, 'is_storable': True,
             'categ_id': self.categories[n % 2].id,
             'dvz_product_department_id': self.departments[n // 2].id,
             'standard_price': 10 + n * 5} for n in range(3)])
        warehouse = self.env['stock.warehouse'].search([
            ('company_id', '=', self.env.company.id)], limit=1)
        for n, product in enumerate(self.products):
            self.env['stock.quant']._update_available_quantity(product, warehouse.lot_stock_id, 5 + n)
        self.domain = [('id', 'in', self.products.ids)]

    def test_grouped_native_values(self):
        for context in ({}, {'to_date': fields.Datetime.now()}):
            products = self.products.with_context(**context)
            groups = self.Product.with_context(**context)._read_group(
                self.domain, ['dvz_product_department_id'], ['total_value:sum', '__count'])
            self.assertEqual(sum(g[2] for g in groups), len(products))
            for dept, value, count in groups:
                expected = products.filtered(lambda p: p.dvz_product_department_id == dept)
                self.assertEqual(count, len(expected))
                self.assertAlmostEqual(value, sum(expected.mapped('total_value')), places=6)
            # The formatted web API must produce the same total and a valid expanded-group domain.
            formatted = self.Product.with_context(**context).formatted_read_group(
                self.domain, ['dvz_product_department_id'], ['total_value:sum', '__count'])
            self.assertAlmostEqual(sum(g['total_value:sum'] for g in formatted),
                                   sum(products.mapped('total_value')), places=6)

    def test_method_group_and_search(self):
        result = self.Product.formatted_read_group(
            self.domain, ['dvz_stock_cost_method'], ['total_value:sum', '__count'])
        self.assertEqual(sum(g['__count'] for g in result), len(self.products))
        self.assertAlmostEqual(sum(g['total_value:sum'] for g in result),
                               sum(self.products.mapped('total_value')), places=6)
        for method, value, count in self.Product._read_group(
                self.domain, ['dvz_stock_cost_method'], ['total_value:sum', '__count']):
            expected = self.products.filtered(lambda p: p.cost_method == method)
            self.assertEqual(count, len(expected))
            self.assertEqual(set(self.Product.search(self.domain + [
                ('dvz_stock_cost_method', '=', method)]).ids), set(expected.ids))
            self.assertAlmostEqual(value, sum(expected.mapped('total_value')), places=6)

    def test_web_monetary_currency_aggregation(self):
        # Regression: the real Odoo 19 grouped list requests a currency
        # array alongside the monetary total. Both fields are non-stored.
        currency_agg = 'company_currency_id:array_agg_distinct'
        aggregates = ['total_value:sum', currency_agg, '__count']
        for context in ({}, {'to_date': fields.Datetime.now()}):
            products = self.products.with_context(**context)
            model = self.Product.with_context(**context)
            for groupby in (['dvz_product_department_id'], ['dvz_stock_cost_method'],
                            ['dvz_product_department_id', 'dvz_stock_cost_method']):
                rows = model._read_group(self.domain, groupby, aggregates)
                self.assertEqual(sum(row[-1] for row in rows), len(products))
                self.assertAlmostEqual(sum(row[-3] for row in rows),
                                       sum(products.mapped('total_value')), places=6)
                for row in rows:
                    self.assertEqual(row[-2], [self.env.company.currency_id.id])
                if len(groupby) == 1:
                    formatted = model.formatted_read_group(self.domain, groupby, aggregates)
                    self.assertAlmostEqual(sum(g['total_value:sum'] for g in formatted),
                                           sum(products.mapped('total_value')), places=6)
                    self.assertTrue(all(g[currency_agg] == [self.env.company.currency_id.id]
                                        for g in formatted))
                    # Exercise the actual RPC entry point with the same aggregate
                    # specifications as the Odoo 19 web client.
                    rpc = model.web_read_group(domain=self.domain, groupby=groupby,
                                               aggregates=aggregates)
                    self.assertTrue(rpc)
            only_currency = model._read_group(self.domain, [], [currency_agg, '__count'])
            self.assertEqual(only_currency, [([self.env.company.currency_id.id], len(products))])
            # Preserve requested aggregate ordering and support empty data.
            reverse = model._read_group(self.domain, [], [currency_agg, 'total_value:sum'])
            self.assertEqual(reverse[0][0], [self.env.company.currency_id.id])
            self.assertAlmostEqual(reverse[0][1], sum(products.mapped('total_value')), places=6)
            empty = model._read_group([('id', 'in', [])], [], aggregates)
            if empty:
                self.assertEqual(empty[0][1], [])
                self.assertEqual(empty[0][2], 0)

    def test_existing_purchase_average_footer_groups(self):
        company = self.env.company
        model = self.Product.with_context(allowed_company_ids=[company.id])
        products = model.browse(self.products.ids)
        costs = dict(zip(products.ids, (10.0, 25.0, 40.0)))
        with patch.object(type(model), '_dvz_purchase_costs', autospec=True, return_value=costs):
            products.invalidate_recordset(['dvz_po_average', 'dvz_po_basis'])
            self.assertAlmostEqual(sum(products.mapped('dvz_po_average')), 75.0, places=2)
            specs = ['dvz_po_average:sum', 'total_value:sum',
                     'company_currency_id:array_agg_distinct', '__count']
            for group in (['dvz_product_department_id'], ['dvz_stock_cost_method']):
                rows = model._read_group(self.domain, group, specs)
                self.assertAlmostEqual(sum(r[-4] for r in rows), 75.0, places=2)
                self.assertAlmostEqual(sum(r[-3] for r in rows), sum(products.mapped('total_value')), places=2)
                self.assertTrue(all(r[-2] == [company.currency_id.id] for r in rows))
            arch = etree.fromstring(model.get_view(view_id=self.env.ref(
                'dvz_stock_valuation.native_stock_valuation_columns').id, view_type='list')['arch'])
            self.assertTrue(arch.xpath('//list/field[@name="dvz_po_average"]/@sum'))
            self.assertTrue(arch.xpath('//list/field[@name="total_value"]/@sum'))
            self.assertFalse(arch.xpath('//list/field[@name="dvz_po_stock_value"]'))

    def test_report_value_matches_purchase_average_and_preserves_native(self):
        company = self.env.company
        model = self.Product.with_context(allowed_company_ids=[company.id])
        products = model.browse(self.products.ids)
        original_costs = products.mapped('standard_price')
        original_native = products.mapped('total_value')
        costs = dict(zip(products.ids, (354.92, 136.27, 0.0)))
        with patch.object(type(model), '_dvz_purchase_costs', autospec=True, return_value=costs):
            products.invalidate_recordset(['dvz_po_average', 'dvz_po_basis', 'dvz_report_total_value'])
            expected = [company.currency_id.round(
                float_round(costs[p.id], precision_digits=2) * p.qty_available) for p in products]
            self.assertEqual(products.mapped('dvz_report_total_value'), expected)
            specs = ['dvz_report_total_value:sum', 'total_value:sum',
                     'company_currency_id:array_agg_distinct', '__count']
            for grouping in (['dvz_product_department_id'], ['dvz_stock_cost_method']):
                rows = model._read_group(self.domain, grouping, specs)
                self.assertAlmostEqual(sum(row[-4] for row in rows), sum(expected), places=2)
                self.assertAlmostEqual(sum(row[-3] for row in rows), sum(original_native), places=2)
                self.assertTrue(all(row[-2] == [company.currency_id.id] for row in rows))
                self.assertTrue(model.web_read_group(domain=self.domain, groupby=grouping,
                                                     aggregates=specs))
            historical = products.with_context(to_date=fields.Datetime.now())
            self.assertEqual(historical.mapped('dvz_report_total_value'),
                             historical.mapped('total_value'))
            self.assertEqual(products.mapped('total_value'), original_native)
            self.assertEqual(products.mapped('standard_price'), original_costs)

    def test_native_view_and_export(self):
        arch = etree.fromstring(self.Product.get_view(view_id=self.env.ref(
            'dvz_stock_valuation.native_stock_valuation_columns').id, view_type='list')['arch'])
        for name in ('avg_cost', 'total_value', 'dvz_report_total_value', 'dvz_stock_cost_method'):
            self.assertEqual(len(arch.xpath('//list/field[@name=$n]', n=name)), 1)
        for name in ('dvz_po_average', 'avg_cost', 'qty_available', 'dvz_report_total_value'):
            self.assertFalse(arch.xpath('//list/field[@name=$n]/@optional', n=name))
        names = [node.get('name') for node in arch.xpath('//list/field')]
        start = names.index('dvz_po_average')
        self.assertEqual(names[start:start + 4],
                         ['dvz_po_average', 'avg_cost', 'qty_available', 'dvz_report_total_value'])
        self.assertEqual(arch.xpath('//list/field[@name="total_value"]/@optional'), ['hide'])
        self.assertNotEqual(arch.xpath('//list/field[@name="dvz_report_total_value"]/@widget'),
                            ['stock_action_field'])
        self.assertEqual(arch.xpath('//list/field[@name="dvz_po_average"]/@column_invisible'),
                         ["context.get('to_date', False)"])
        self.assertEqual(arch.xpath('//list/field[@name="avg_cost"]/@column_invisible'),
                         ["not context.get('to_date', False)"])
        for name in ('qty_available', 'dvz_report_total_value'):
            self.assertFalse(arch.xpath('//list/field[@name=$n]/@column_invisible', n=name))
        self.assertEqual(arch.xpath('//list/field[@name="dvz_stock_cost_method"]/@column_invisible'), ['True'])
        self.assertFalse(arch.xpath('//list/field[@name="dvz_stock_cost_method"]/@optional'))
        for name in ('dvz_po_average', 'dvz_po_basis'):
            self.assertEqual(len(arch.xpath('//list/field[@name=$n]', n=name)), 1)
        self.assertEqual(len(arch.xpath('//list/header/button[@name="action_dvz_apply_po_average"]')), 1)
        action = self.Product.dvz_export_native_stock_valuation(self.domain,
                    ['dvz_product_department_id', 'dvz_stock_cost_method'], self.products.ids)
        self.assertEqual(action['type'], 'ir.actions.act_url')
        self.assertIn('filename_field=file_name', action['url'])

    def test_purchase_average_field_ownership_and_no_automatic_cost_write(self):
        for model_name in ('product.product', 'product.template'):
            for name in ('dvz_po_average', 'dvz_po_basis'):
                field = self.env.ref(
                    'dvz_stock_valuation.field_%s__%s' % (model_name.replace('.', '_'), name))
                self.assertEqual(field.model, model_name)
                self.assertEqual(field.name, name)
        product = self.Product.create({'name': 'No PO cost test', 'is_storable': True,
                                       'standard_price': 15})
        self.assertEqual(product.dvz_po_average, 0)
        before = product.standard_price
        product.action_dvz_apply_po_average()
        self.assertEqual(product.standard_price, before)

    def test_ordinary_stock_is_not_valuation(self):
        arch = etree.fromstring(self.Product.get_view(view_id=self.env.ref(
            'stock.product_product_stock_tree').id, view_type='list')['arch'])
        for name in ('dvz_po_average', 'dvz_po_basis', 'dvz_stock_cost_method', 'dvz_report_total_value'):
            self.assertFalse(arch.xpath('//list/field[@name=$n]', n=name))
        self.assertFalse(arch.xpath('//list/header/button[@name="action_dvz_apply_po_average"]'))
        self.assertTrue(arch.xpath('//list/header/button[@name="action_dvz_manual_reserve"]'))
        for name in ('avg_cost', 'total_value', 'cost_method'):
            for node in arch.xpath('//list/field[@name=$n]', n=name):
                self.assertEqual(node.get('column_invisible'), 'True')
                self.assertIsNone(node.get('optional'))
        search = etree.fromstring(self.Product.get_view(view_id=self.env.ref(
            'stock.product_search_form_view_stock_report').id, view_type='search')['arch'])
        self.assertFalse(search.xpath('//filter[@name="dvz_valuation_group_method"]'))
        self.assertTrue(search.xpath('//filter[@name="dvz_ws_nonzero"]'))
