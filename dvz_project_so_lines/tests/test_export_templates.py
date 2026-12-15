"""Offline tests for selection, workbook content, template access and view wiring."""
import ast
import base64
from io import BytesIO
from types import SimpleNamespace as Obj
import unittest
from xml.etree import ElementTree as ET

import openpyxl

import test_line_values as fixtures


ROOT = fixtures.ROOT
columns = fixtures.load_file('column_export')


def sample(n=2):
    rows = fixtures.ExcelTest().values(n)
    for index, row in enumerate(rows, 1):
        so = row.sale_line_id
        so.dvz_pdc_number = index + 3
        so.dvz_pdc_delivery_refs = 'OUT/001' if index == 2 else ''
        so.product_uom_id = Obj(name='Unit')
        so.product_uom_qty, so.qty_delivered = index, index - 1
        so.dvz_pdc_remaining = 1
        row.expense_account_id = False
    return rows


def functions(path, cls):
    tree = ast.parse((ROOT / 'models' / path).read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    funcs = [n for n in node.body if isinstance(n, ast.FunctionDef)]
    for m in funcs:
        m.decorator_list = []
    env = dict(COLUMN_KEYS=columns.COLUMN_KEYS, UserError=ValueError,
               ValidationError=ValueError, AccessError=PermissionError, _=lambda s:s)
    exec(compile(ast.Module(body=funcs, type_ignores=[]), path, 'exec'),env)
    return Obj(**env)


template = functions('export_template.py','SalesExportTemplate')
detail = functions('so_report.py','CostSalesOrderLine')


class TemplateTests(unittest.TestCase):
    def test_columns_and_form_match_exactly(self):
        view = ET.parse(ROOT / 'views/export_template.xml')
        opts = [e.get('name')[4:] for e in view.findall('.//form//field')
                if e.get('name').startswith('col_')]
        tree = ast.parse((ROOT/'models/export_template.py').read_text())
        fields = {stmt.targets[0].id[4:]: stmt.value.keywords[0].value.value
                  for stmt in ast.walk(tree) if isinstance(stmt,ast.Assign)
                  and isinstance(stmt.targets[0],ast.Name) and stmt.targets[0].id.startswith('col_')}
        self.assertEqual(len(opts),43)
        self.assertCountEqual(opts, columns.COLUMN_KEYS)
        self.assertEqual(fields, {c[0]:c[1] for c in columns.COLUMNS})
        self.assertEqual(len(set(fields.values())),43)
        self.assertEqual(view.find('.//footer/button').get('name'),'action_save_and_use')

    def test_no_hidden_input_columns(self):
        rows = sample()
        rows[0].report_so_delivered_amount_valid = False
        keys = ['report_so_delivered_amount', 'report_so_to_deliver_qty', 'dvz_product_code']
        data = columns.render_selected_xlsx(rows,'SAR',{},keys)
        book = openpyxl.load_workbook(BytesIO(data),data_only=True)
        self.assertEqual(book.sheetnames, ['All SO Lines'])
        sheet = book.active
        self.assertEqual(sheet.max_column,3)
        self.assertFalse(any(c.hidden for c in sheet.column_dimensions.values()))
        self.assertEqual([c.value for c in sheet[1]],['Product Code','SO Qty to be delivered',
                                                      'Material Cost In SAR (Delivered)'])
        self.assertEqual([c.value for c in sheet[2]],['X1',1,None])
        self.assertEqual([c.value for c in sheet[3]],['X1',1,10])
        self.assertEqual([c.value for c in sheet[4]],['Total',2,10])
        self.assertTrue(all(c.comment is None for row in sheet for c in row))
        self.assertEqual(sheet.auto_filter.ref,'A1:C3')
        raw = openpyxl.load_workbook(BytesIO(data)).active
        self.assertEqual(raw['C3'].data_type,'n')
        self.assertEqual(raw['C4'].value,'=SUM(C2:C3)')

    def test_column_j_stock_qty_respects_lock_and_totals(self):
        keys = ['row_number', 'dvz_product_code', 'product_name', 'report_so_ordered_qty',
                'report_so_delivered_qty', 'report_so_to_deliver_qty', 'report_po_ordered_qty',
                'report_po_received_qty', 'report_po_to_receive_qty', 'receipt_stock_qty']
        balances = [0, 49, -30, -26, -16, 15, 5]
        for locked in (False, True):
            lines = []
            for i, delta in enumerate(balances, 1):
                so = Obj(id=i, name='Example', order_id=Obj(locked=locked),
                         product_id=Obj(id=i, name='Item', default_code='X', uom_id=Obj(id=1)))
                data = fixtures.allocate([fixtures.sale(i, 60, 60 - delta)],
                                         [fixtures.purchase(60, 60, 600)], locked=locked)
                row = Obj(**fixtures.M._line_values(i, so, data[i], True))
                self.assertTrue(row.receipt_stock_qty_valid)
                lines.append(row)
            expected = balances if locked else [min(0, q) for q in balances]
            self.assertEqual([row.receipt_stock_qty for row in lines], expected)
            data = columns.render_selected_xlsx(lines, 'SAR', {}, keys)
            sheet = openpyxl.load_workbook(BytesIO(data), data_only=True).active
            self.assertEqual(sheet['J1'].value, 'Stock Qty')
            self.assertEqual([cell.value for cell in sheet['J'][1:-1]], expected)
            self.assertTrue(all(cell.data_type == 'n' for cell in sheet['J'][1:]))
            self.assertIn('[Red]', sheet['J4'].number_format)
            self.assertEqual(sheet['J9'].value, sum(expected))
            self.assertEqual(sheet['H9'].value, 420)

    def test_all_choices(self):
        rows=sample()
        data=columns.render_selected_xlsx(rows,'SAR',{'direct':'Direct Cost'},columns.COLUMN_KEYS)
        sheet=openpyxl.load_workbook(BytesIO(data),data_only=True).active
        headings=[c.value for c in sheet[1]]
        self.assertEqual(headings,[c[1] for c in columns.COLUMNS])
        cell=lambda title, i:sheet.cell(i, headings.index(title)+1)
        self.assertEqual(cell('Description',2).data_type,'s')
        self.assertEqual(cell('SO Line No.',2).value,4)
        self.assertEqual(cell('Sales Order',2).value,'S00020')
        self.assertEqual(cell('SO Delivered Qty',2).value,0)
        self.assertEqual(cell('SO Lines',3).value,'OUT/001')
        self.assertEqual(cell('Source entries',4).value,1)
        self.assertEqual(cell('Overall Cost In SAR',4).value,120.07)

    def test_literal_strings_and_text_only(self):
        rows=sample()
        rows[0].sale_line_id.name='=3+3'
        rows[1].sale_line_id.name='https://example.com'
        data=columns.render_selected_xlsx(rows,'SAR',{},['order_description'])
        sheet=openpyxl.load_workbook(BytesIO(data)).active
        self.assertEqual(sheet.dimensions,'A1:A3')
        self.assertEqual(sheet['A2'].data_type,'s')
        self.assertIsNone(sheet['A3'].hyperlink)

    def test_reject_empty_unknown_or_foreign(self):
        for requested in [[],['row_number','anything'],['sale_line_id.name']]:
            with self.assertRaises(ValueError):
                columns.render_selected_xlsx(sample(),'SAR',{},requested)
        with self.assertRaises(ValueError):
            columns.render_selected_xlsx(sample(),'USD',{},['date'])

    def test_download_uses_chosen_fields_for_all_pages(self):
        rows=sample(125)
        wizard=Obj(ensure_one=lambda:None,check_access=lambda op:None, dvz_pdc_ready=True,
                   dvz_pdc_issue=False,currency_id=Obj(name='SAR'),dvz_pdc_product_line_ids=rows,
                   dvz_pdc_display_count=len(rows),_name='dvz.delivery.cost.summary',id=3,
                   dvz_pdc_all_line_ids=rows.mapped('sale_line_id'),export_file=b'original',
                   dvz_pdc_template_id=Obj(_for_report=lambda w:['order_ref','amount']),
                   env={'dvz.delivery.cost.product.line':Obj(_fields={'category':Obj(selection=[])})})
        wizard.write=lambda data:vars(wizard).update(data)
        fixtures.M.action_dvz_pdc_export_lines(wizard)
        sheet=openpyxl.load_workbook(BytesIO(base64.b64decode(wizard.dvz_pdc_xlsx)),data_only=True).active
        self.assertEqual(sheet.dimensions,'A1:B127')
        self.assertEqual(sheet['A126'].value,'S00020')
        self.assertAlmostEqual(sheet['B127'].value,120.07)
        self.assertEqual(wizard.export_file,b'original')

    def test_owner_and_company_checks(self):
        class Saved:
            ensure_one=lambda self:None
            check_access=lambda self, operation:None
            _column_keys=template._column_keys
            _for_report=template._for_report
            def __getitem__(self,name):
                return name in self.checked
        t=Saved()
        t.user_id=7
        t.company_id=2
        t.checked={'col_order_ref','col_report_unit_cost'}
        t.env=Obj(user=7,companies=[1,2])
        w=Obj(ensure_one=lambda:None,company_id=2)
        self.assertEqual(t._for_report(w), ['order_ref','report_unit_cost'])
        for w.company_id,t.env.user,t.env.companies in [(2,4,[1,2]),(1,7,[1,2]),(2,7,[1])]:
            with self.assertRaises(PermissionError):
                t._for_report(w)
        t.env.companies=[2]
        t.checked.clear()
        with self.assertRaises(ValueError):
            t._for_report(w)
        for key in ['user_id','company_id']:
            with self.assertRaises(PermissionError):
                template.write(t,{key:5})

    def test_save_and_use(self):
        wizard=Obj()
        wizard.exists=lambda:wizard
        wizard.check_access=lambda mode:self.assertEqual(mode,'write')
        wizard.write=lambda values:vars(wizard).update(values)
        class Session(dict):
            context={'dvz_pdc_wizard_id':23}
        env=Session({'dvz.delivery.cost.summary':Obj(browse=lambda key: wizard if key==23 else None)})
        saved=Obj(id=12,env=env,ensure_one=lambda:None,_for_report=lambda w:self.assertIs(w,wizard))
        self.assertEqual(template.action_save_and_use(saved)['type'],'ir.actions.act_window_close')
        self.assertEqual(wizard.dvz_pdc_template_id,12)

    def test_expanded_row_and_view_scope(self):
        rows=sample()
        rows.append(Obj(sale_line_id=False))
        detail._compute_dvz_line_info(rows)
        self.assertEqual(rows[0].dvz_line_info['description'],'Test item 0')
        self.assertEqual(rows[0].dvz_line_info['delivered'],0)
        self.assertEqual(rows[1].dvz_line_info['transfers'],'OUT/001')
        self.assertFalse(rows[2].dvz_line_info)
        form=ET.parse(ROOT/'views/all_so_lines.xml')
        field=form.find(".//field[@name='dvz_pdc_product_line_ids']")
        self.assertEqual(field.get('widget'),'dvz_expandable_so_lines')
        self.assertEqual(field.find(".//field[@name='dvz_line_info']").get('column_invisible'),'1')
        manifest=ast.literal_eval((ROOT/'__manifest__.py').read_text())
        for path in manifest['assets']['web.assets_backend']:
            self.assertTrue((ROOT.parent/path).is_file())
        ui=ET.parse(ROOT/'static/src/xml/expandable_lines.xml')
        self.assertEqual(ui.find('t').get('t-inherit-mode'),'primary')
        self.assertIsNotNone(ui.find('.//button[@t-att-aria-expanded]'))


if __name__ == '__main__':
    unittest.main()
