from lxml import etree as ET
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestStockWorkspace(TransactionCase):
    def test_combined_stock_views(self):
        products = self.env['product.product']
        def view(xmlid, kind):
            return ET.fromstring(products.get_view(
                view_id=self.env.ref(xmlid).id, view_type=kind)['arch'])
        tree = view('stock.product_product_stock_tree','list')
        for field in ['dvz_product_department_id','dvz_product_system_id','dvz_product_brand_id']:
            self.assertEqual(products._fields[field].type, 'many2one')
            self.assertEqual(len(tree.xpath("//field[@name=$name]", name=field)),1)
        for field in ['dvz_alloc_project_ids','dvz_alloc_customer_ids']:
            self.assertEqual(products._fields[field].type,'many2many')
            self.assertFalse(products._fields[field].store)
            self.assertEqual(tree.xpath("//field[@name=$name]/@optional",name=field),['hide'])
        self.assertEqual(tree.xpath("//field[@name='free_qty']/@string"),['Spare Qty'])
        self.assertEqual(len(tree.xpath("//header/button[@name='action_dvz_manual_reserve']")),1)
        search=view('stock.product_search_form_view_stock_report','search')
        for label in ('Brand','System','Department'):
            self.assertEqual(len(search.xpath("//filter[@string=$name][contains(@context,'group_by')]",name=label)),1)

    def test_blank_and_selected_reserve(self):
        product = self.env['product.product'].create({'name':'Workspace QA','is_storable':True})
        before=self.env['dvz.reserve'].search_count([])
        for selection in [self.env['product.product'],product]:
            action=selection.action_dvz_manual_reserve()
            self.assertEqual(action['res_model'],'dvz.reserve')
            self.assertEqual([x[2]['product_id'] for x in action['context']['default_line_ids']],selection.ids)
        self.assertEqual(before,self.env['dvz.reserve'].search_count([]))
        self.assertEqual(product.action_dvz_by_project()['context']['group_by'][0],'dvz_project_id')
        self.assertEqual(product.action_dvz_by_customer()['context']['group_by'][0],'dvz_report_customer_id')
