from lxml import etree
from odoo.tools.safe_eval import safe_eval
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestStockValuationConfiguration(TransactionCase):
    def test_report_defaults_do_not_change_costing(self):
        company = self.env.company
        before = company.cost_method
        wizard = self.env['dvz.stock.valuation.configuration'].create({
            'company_cost_method': 'fifo' if before != 'fifo' else 'average',
            'report_method': 'average',
            'report_group': 'department_system_brand',
        })
        wizard.action_save_report_defaults()
        self.assertEqual(company.cost_method, before)
        self.assertEqual(company.dvz_valuation_report_method, 'average')
        self.assertEqual(company.dvz_valuation_report_group, 'department_system_brand')
        again = wizard.create({})
        self.assertEqual(again.report_method, 'average')
        self.assertEqual(again.report_group, 'department_system_brand')
        self.assertEqual(again.company_cost_method, before)
        action = again.action_open_stock()
        self.assertEqual(action['res_model'], 'product.product')
        self.assertTrue(action['context']['dvz_stock_valuation_report'])
        self.assertIn((self.env.ref('dvz_stock_valuation.native_stock_valuation_columns').id, 'list'),
                      [tuple(view) for view in action['views']])
        self.assertEqual(action['context']['search_default_dvz_valuation_average'], 1)
        self.assertEqual(action['context']['allowed_company_ids'], [company.id])
        self.assertEqual(action['context']['group_by'],
                         ['dvz_product_department_id', 'dvz_product_system_id', 'dvz_product_brand_id'])
        self.assertEqual(company.cost_method, before)
        self.assertEqual(again.action_open_product_categories()['res_model'], 'product.category')

    def test_default_all_methods_and_no_group(self):
        wizard = self.env['dvz.stock.valuation.configuration'].create({
            'report_method': 'all', 'report_group': 'none'})
        action = wizard.action_open_stock()
        self.assertNotIn('group_by', action['context'])
        for method in ('standard', 'average', 'fifo'):
            self.assertNotIn('search_default_dvz_valuation_' + method, action['context'])

    def test_configuration_view(self):
        view = self.env.ref('dvz_stock_valuation.stock_valuation_configuration_form')
        result = self.env['dvz.stock.valuation.configuration'].get_view(view_id=view.id, view_type='form')
        arch = etree.fromstring(result['arch'])
        for name in ('company_cost_method', 'report_method', 'report_group'):
            self.assertEqual(len(arch.xpath("//field[@name=$name]", name=name)), 1)
        self.assertEqual(len(arch.xpath("//button[@name='action_apply_costing_method'][@confirm]")), 1)
        self.assertEqual(self.env.ref('dvz_stock_valuation.stock_valuation_configuration_menu').parent_id,
                         self.env.ref('stock.menu_stock_config_settings'))

    def test_separate_valuation_menu_and_history(self):
        menu = self.env.ref('dvz_stock_valuation.stock_valuation_report_menu')
        self.assertEqual(menu.parent_id, self.env.ref('stock.menu_warehouse_report'))
        action = menu.action._get_action_dict()
        list_view = self.env.ref('dvz_stock_valuation.native_stock_valuation_columns')
        search_view = self.env.ref('dvz_stock_valuation.native_stock_valuation_search')
        self.assertEqual(list_view.mode, 'primary')
        self.assertEqual(search_view.mode, 'primary')
        self.assertIn((list_view.id, 'list'), [tuple(view) for view in action['views']])
        context = action['context']
        if isinstance(context, str):
            context = safe_eval(context)
        self.assertTrue(context['dvz_stock_valuation_report'])
        self.assertNotIn('group_by', context)
        self.assertNotIn('search_default_dvz_valuation_average', context)
        self.assertEqual(list_view.inherit_id, self.env.ref('dvz_stock_workspace.stock_workspace'))
        self.assertEqual(search_view.inherit_id, self.env.ref('dvz_stock_workspace.stock_search'))
        self.assertEqual(menu.action.view_id, list_view)
        self.assertEqual(menu.action.search_view_id, search_view)
        from odoo import fields
        wizard = self.env['stock.quantity.history'].with_context(
            dvz_stock_valuation_report=True).create({'inventory_datetime': fields.Datetime.now()})
        result = wizard.open_at_date()
        self.assertTrue(result['context']['to_date'])
        self.assertTrue(result['context']['dvz_stock_valuation_report'])
        self.assertIn((list_view.id, 'list'), [tuple(view) for view in result['views']])
