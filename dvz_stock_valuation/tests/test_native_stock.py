from lxml import etree
from odoo import fields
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

    def test_native_view_and_export(self):
        arch = etree.fromstring(self.Product.get_view(view_id=self.env.ref(
            'stock.product_product_stock_tree').id, view_type='list')['arch'])
        for name in ('avg_cost', 'total_value', 'dvz_stock_cost_method'):
            self.assertEqual(len(arch.xpath('//list/field[@name=$n]', n=name)), 1)
        self.assertEqual(arch.xpath('//list/field[@name="total_value"]/@optional'), ['show'])
        self.assertEqual(arch.xpath('//list/field[@name="avg_cost"]/@optional'), ['show'])
        action = self.Product.dvz_export_native_stock_valuation(self.domain,
                    ['dvz_product_department_id', 'dvz_stock_cost_method'], self.products.ids)
        self.assertEqual(action['type'], 'ir.actions.act_url')
        self.assertIn('filename_field=file_name', action['url'])
