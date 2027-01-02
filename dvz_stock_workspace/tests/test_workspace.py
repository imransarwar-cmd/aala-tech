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
            self.assertEqual(len(tree.xpath("//field[@name=$name][@optional='hide']",name=field)),1)
        self.assertEqual(tree.xpath("//field[@name='free_qty']/@string"),['Spare Qty'])
        self.assertEqual(len(tree.xpath("//header/button[@name='action_dvz_manual_reserve']")),1)
        self.assertFalse(tree.xpath("//header/button[starts-with(@name, 'action_dvz_by_')]"))
        for name in ("dvz_history_link", "dvz_buffer_qty"):
            self.assertTrue(tree.xpath("//field[@name=$n][@optional='hide']", n=name))
        self.assertFalse(tree.xpath("//button[@name='action_dvz_history']"))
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

    def test_shortage_across_lines(self):
        from odoo.exceptions import UserError
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        product = self.env['product.product'].create({'name':'Workspace split demand','is_storable':True})
        self.env['stock.quant']._update_available_quantity(product, wh.lot_stock_id, 5)
        partner = self.env['res.partner'].create({'name':'Workspace customer'})
        draft = self.env['dvz.reserve'].create({
            'warehouse_id':wh.id, 'partner_id':partner.id,
            'line_ids':[(0,0,{'product_id':product.id,'quantity':qty}) for qty in (3,4)],
        })
        self.assertTrue(draft.dvz_warning)
        self.assertEqual(draft.line_ids.mapped('dvz_on_hand'), [5,5])
        with self.assertRaises(UserError):
            draft.action_dvz_confirm()
        self.assertFalse(draft.move_ids)
        result = draft.action_dvz_partial()
        self.assertEqual(result['params']['type'], 'warning')
        self.assertEqual(draft.reserved_qty, 5)
        self.assertEqual(sum(draft.line_ids.mapped('remaining_qty')), 2)
        self.assertEqual(product.qty_available, 5)
        self.assertEqual(product.inventory_reserved_qty, 5)
        self.assertIn(partner, product.dvz_alloc_customer_ids)

    def test_manual_confirmation_message(self):
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        product = self.env['product.product'].create({'name':'Workspace confirmation','is_storable':True})
        self.env['stock.quant']._update_available_quantity(product, wh.lot_stock_id, 732)
        partner = self.env['res.partner'].create({'name':'Workspace test partner'})
        for qty in (309, 50):
            draft = self.env['dvz.reserve'].create({
                'warehouse_id':wh.id, 'partner_id':partner.id,
                'line_ids':[(0,0,{'product_id':product.id,'quantity':qty})],
            })
            params = draft.action_dvz_confirm()['params']
            self.assertEqual(params['type'], 'success')
            self.assertIn(str(qty), params['message'])
            self.assertEqual(draft.reserved_qty, qty)
        self.assertEqual(product.qty_available, 732)
        self.assertEqual(product.inventory_reserved_qty, 359)
        self.assertEqual(product.free_qty, 373)

    def test_dashboard_cards_open_full_stock_report(self):
        products = self.env['product.product'].create([
            {'name': 'Workspace dashboard %s' % n, 'is_storable': True}
            for n in range(5)])
        stock_view_id = self.env.ref('stock.product_product_stock_tree').id
        search_view_id = self.env.ref('stock.product_search_form_view_stock_report').id
        context = {'warehouse_id': self.env['stock.warehouse'].search([
            ('company_id', '=', self.env.company.id)], limit=1).id,
            'allowed_company_ids': self.env.companies.ids}
        main_arch = ET.fromstring(products.get_view(view_id=stock_view_id, view_type='list')['arch'])
        main_columns = main_arch.xpath('//list/field/@name')
        for name in ('dvz_product_department_id', 'dvz_product_system_id',
                     'dvz_product_brand_id', 'default_code', 'display_name',
                     'qty_available', 'inventory_reserved_qty', 'free_qty',
                     'incoming_qty', 'outgoing_qty', 'uom_id'):
            self.assertIn(name, main_columns)
        for index, key in enumerate(('products', 'reserved', 'spare', 'below', 'negative')):
            selection = products[index].with_context(**context)
            action = selection.action_dvz_snapshot(key)
            self.assertEqual(action['res_model'], 'product.product')
            self.assertEqual(action['views'][0], (stock_view_id, 'list'))
            self.assertEqual(action['search_view_id'], (search_view_id, 'search'))
            self.assertEqual(action['domain'], [('id', 'in', selection.ids)])
            self.assertEqual(action['context']['warehouse_id'], context['warehouse_id'])
            self.assertEqual(action['context']['allowed_company_ids'], context['allowed_company_ids'])
            self.assertTrue(action['context']['dvz_workspace_snapshot'])
            for operation in ('create', 'edit', 'delete'):
                self.assertFalse(action['context'][operation])
            action_arch = ET.fromstring(products.get_view(
                view_id=action['views'][0][0], view_type='list')['arch'])
            self.assertEqual(action_arch.xpath('//list/field/@name'), main_columns)
            empty_action = products.browse([]).action_dvz_snapshot(key)
            self.assertEqual(empty_action['domain'], [('id', 'in', [])])
        history = products.action_dvz_history()
        self.assertEqual(history['res_model'], 'stock.move')
        self.assertEqual(history['views'][0], (
            self.env.ref('dvz_stock_workspace.history_list').id, 'list'))

    def test_summary_beyond_page_and_history(self):
        items = self.env['product.product'].create([
            {'name': 'Snapshot %03d' % n, 'is_storable': True} for n in range(81)])
        model = self.env['product.product']
        data = model.dvz_stock_overview([('id', 'in', items.ids)])
        self.assertEqual(set(data['products']), set(items.ids))
        self.assertEqual(model.dvz_stock_overview([('id','=',items[-1].id)])['products'], items[-1].ids)
        self.assertIn(('product_id','in',items.ids), items.action_dvz_history()['domain'])
        self.assertEqual(items.action_dvz_snapshot('products')['domain'], [('id','in',items.ids)])
        for key, field in [('project','dvz_project_id'),('customer','dvz_report_customer_id')]:
            action = model.dvz_group_allocations([('id','=',items[-1].id)], key)
            self.assertEqual(action['context']['group_by'][0], field)
            self.assertIn(('product_id','in',items[-1].ids), action['domain'])
            self.assertEqual(model.dvz_group_allocations([('id','=',0)], key)['domain'], [('id','=',0)])

    def test_lookup_views(self):
        for ref in ('dvz_stock_workspace.manual_popup',
                    'dvz_stock_reserve.view_dvz_reservation_form'):
            arch = ET.fromstring(self.env['dvz.reserve'].get_view(
                view_id=self.env.ref(ref).id, view_type='form')['arch'])
            for name in ('dvz_workspace_so_id', 'partner_id', 'dvz_lookup_code',
                         'dvz_workspace_account_id', 'project_id'):
                self.assertEqual(len(arch.xpath("//field[@name=$n]", n=name)), 1)

    def test_lookup_code_and_customer(self):
        company = self.env.company
        plan = self.env['account.analytic.plan'].create({'name': 'Stock lookup test'})
        account = self.env['account.analytic.account'].create({
            'name': 'Lookup project', 'code': 'DVZ-TEST-00983',
            'plan_id': plan.id, 'company_id': company.id})
        partner = self.env['res.partner'].create({'name': 'SO lookup test'})
        order = self.env['sale.order'].new({'name': 'S-LOOKUP', 'company_id': company.id,
                                           'partner_id': partner.id, 'state': 'sale'})
        record = self.env['dvz.reserve'].new({'company_id': company.id})
        record.dvz_workspace_so_id = order
        record._dvz_lookup_order()
        self.assertEqual(record.partner_id, partner)
        self.assertEqual(record.sale_reference, order.name)
        record.dvz_lookup_code = '  DVZ-TEST-00983 '
        record._dvz_lookup_by_code()
        self.assertEqual(record.dvz_workspace_account_id, account)
        record.dvz_lookup_code = 'DVZ-MISSING-00983'
        self.assertIn('warning', record._dvz_lookup_by_code())
        self.assertFalse(record.dvz_workspace_account_id)
        self.assertFalse(record.project_id)
        record.dvz_workspace_so_id = False
        record._dvz_lookup_order()
        self.assertFalse(record.partner_id)

    def test_avg_cost_grid(self):
        products = self.env['product.product']
        arch = ET.fromstring(products.get_view(
            view_id=self.env.ref('stock.product_product_stock_tree').id, view_type='list')['arch'])
        for field, mode in [('display_name','hide'), ('dvz_description','show'),
                            ('dvz_po_average','hide'), ('avg_cost','show'), ('total_value','show'), ('uom_id','show')]:
            self.assertEqual(arch.xpath('//list/field[@name=$name]/@optional', name=field), [mode])
        product = products.create({'name':'DVZ test switch','default_code':'DVZ-A900','is_storable':True})
        self.assertEqual(product.dvz_description, 'DVZ test switch')
        self.assertEqual(product.dvz_po_average, 0)
        before = product.standard_price
        product.action_dvz_apply_po_average()
        self.assertEqual(product.standard_price, before)
