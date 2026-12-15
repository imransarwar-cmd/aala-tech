"""Run locally with unittest, xlsxwriter and openpyxl, without installing Odoo."""
import ast
import base64
import importlib.util
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace as Obj
import unittest
from zipfile import ZipFile

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / 'models'


def load_file(name):
    spec = importlib.util.spec_from_file_location(name, MODELS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


allocation = load_file('so_allocation')
workbook = load_file('so_workbook')


def balance(purchased, delivered, closed):
    if None in (purchased, delivered):
        return None
    net = purchased - delivered
    return net if net < 0 or closed else 0.0


def test_methods():
    path = MODELS / 'so_report.py'
    tree = ast.parse(path.read_text())
    ns = dict(known_sum=allocation.known_sum, allocate_product=allocation.allocate_product,
              render_selected_xlsx=load_file("column_export").render_selected_xlsx,
              render_lines_xlsx=workbook.render_lines_xlsx, _=lambda x: x,
              _normalized_quantity=lambda q, src, target: None if src is None else q * src.factor / target.factor,
              _line_uom=lambda row: row.uom, _report_stock_balance=balance,
              _report_rate=lambda amount,q,cur: amount * {'SAR':1.0,'USD':3.75}[cur] / q if q else None,
              _po_project_percent=lambda po, account: po.share, fields=Obj(Command=Obj(
                  set=lambda ids: list(ids), clear=lambda: (5,0,0), create=lambda values: (0,0,values))),
              UserError=ValueError, base64=base64, defaultdict=defaultdict, lru_cache=lru_cache)
    methods = [x for x in tree.body if isinstance(x,ast.FunctionDef)]
    for cls in tree.body:
        if isinstance(cls, ast.ClassDef) and cls.name == 'CostSummarySOReport':
            methods += [m for m in cls.body if isinstance(m,ast.FunctionDef) and m.name!='action_refresh']
    for func in methods:
        func.decorator_list=[]
    exec(compile(ast.Module(body=methods,type_ignores=[]), str(path), 'exec'),ns)
    return Obj(**ns)


M = test_methods()


class Rows(list):
    @property
    def ids(self):
        return [v.id for v in self]

    def sorted(self, key):
        return Rows(sorted(self, key=key))

    def mapped(self, name):
        values = [getattr(v,name) for v in self]
        return values if name in ('name','display_name') else Rows(values)

    def check_access(self, action):
        assert action=='read'

    def search(self, domain):
        self.domain = domain
        return self


def sale(i,q,d):
    return dict(id=i, ordered=q, delivered=d)


def purchase(q=8, received=4, money=80, targets=()):
    return dict(id=15,order_id=2,ordered=q,received=received,amount=money,
                full_ordered=q*2,full_received=received*2,targets=targets,linked=True)


def source(amount, targets=(), category='direct'):
    return dict(id=1,quantity=10,amount=amount,category=category,targets=targets,
                partner_id=9,move_id=2,date='2026-10-01',description='Test')


def allocate(sales, orders=(), ledger=(), locked=False, rate=20):
    return allocation.allocate_product(sales,orders,ledger,closed=locked,sar=True,rounding=.01,
                                       stock_balance=balance,latest_rate=lambda:rate)


class AllocationTest(unittest.TestCase):
    def test_shared_po_and_signed_postings(self):
        rows=allocate([sale(1,2,1),sale(2,6,0)],[purchase()],
                      [source(101.01),dict(source(-1.01,category='indirect'),id=2,quantity=0)])
        a,b=rows[1],rows[2]
        self.assertEqual([a['report']['po_ordered_qty'],b['report']['po_ordered_qty']],[2,6])
        self.assertEqual([a['report']['po_received_qty'],b['report']['po_received_qty']],[1,3])
        self.assertEqual([a['report']['so_delivered_qty'],b['report']['so_delivered_qty']],[1,0])
        self.assertEqual([a['report']['so_to_deliver_qty'],b['report']['so_to_deliver_qty']],[1,6])
        self.assertEqual([a['report']['po_ordered_amount'],b['report']['po_ordered_amount']],[20,60])
        self.assertAlmostEqual(a['amount'],25)
        self.assertAlmostEqual(b['amount'],75)
        self.assertEqual([a['quantity'],b['quantity']],[2.5,7.5])
        self.assertEqual([a['po_full_ordered_qty'],b['po_full_ordered_qty']],[4,12])
        self.assertEqual(a['category'],'mixed')

    def test_direct_links_and_filtered_orders(self):
        rows=allocate([sale(1,2,1),sale(2,6,0)],
                      [purchase(),purchase(10,6,200,(1,)),purchase(1,1,50,(777,))],
                      [source(100),source(10,(2,)),source(600,(888,))])
        self.assertEqual([r['amount'] for r in rows.values()], [25,85])
        self.assertEqual([r['report']['po_ordered_qty'] for r in rows.values()], [12,6])
        self.assertEqual([r['report']['po_ordered_amount'] for r in rows.values()], [220,60])
        self.assertEqual([r['report']['po_received_qty'] for r in rows.values()], [7,3])

    def test_repeated_codes_preserve_pennies_and_credits(self):
        for amount in [10.01, .01, 0, -10.01, -1.0, 1.03]:
            weights=allocation.shares([sale(i,1,0) for i in range(3)])
            values=allocation.split_money(amount,weights,.01)
            self.assertAlmostEqual(sum(values.values()),amount)
            self.assertTrue(all(abs(v-round(v,2)) < 1e-9 for v in values.values()))
        self.assertEqual(allocation.split_money(100, weights, .01),{0:33.34,1:33.33,2:33.33})

    def test_many_small_postings_split_once(self):
        ledger=[dict(source(.01),id=i) for i in range(100)]
        r=allocate([sale(1,1,0),sale(2,1,0)],[],ledger)
        for row in r.values():
            self.assertAlmostEqual(row['amount'],.5)

    def test_unknown_unit_does_not_hide_the_order(self):
        r=allocate([sale(1,None,0),sale(2,3,0)],[purchase()],[source(30)])
        self.assertEqual(len(r),2)
        self.assertIsNone(r[1]['report']['so_ordered_qty'])
        self.assertEqual(sum(v['amount'] for v in r.values()),30)
        self.assertIn('No usable ordered quantity ratio',r[1]['warnings'][0])

    def test_receipt_stock_by_sales_order(self):
        sales = [dict(sale(1, 60, 0), locked=False, so_native_delivered=11),
                 dict(sale(2, 60, 0), locked=True, so_native_delivered=11),
                 dict(sale(3, 60, 0), locked=False, so_native_delivered=90)]
        rows = allocate(sales, [purchase(180, 180, 1800)])
        self.assertEqual([row['receipt_stock_qty'] for row in rows.values()], [0, 49, -30])
        self.assertEqual([row['report']['stock_qty'] for row in rows.values()], [0, 0, 0])
        self.assertEqual([row['report']['po_received_qty'] for row in rows.values()], [60, 60, 60])
        sales[0]['locked'], sales[1]['locked'] = True, False
        rows = allocate(sales, [purchase(180, 180, 1800)])
        self.assertEqual([row['receipt_stock_qty'] for row in rows.values()], [49, 0, -30])

    def test_invalid_receipt_stock_stays_unavailable(self):
        for lock in (False, True):
            rows = allocate([dict(sale(1, 10, 0), so_native_delivered=None)],
                            [purchase(10, 5, 100)], locked=lock)
            self.assertIsNone(rows[1]['receipt_stock_qty'])
            unknown = dict(purchase(10, 5, 100), received=None, full_received=None)
            rows = allocate([sale(1, 10, 0)], [unknown], locked=lock)
            self.assertIsNone(rows[1]['receipt_stock_qty'])

    def test_uneven_shipping_and_stock_lock(self):
        sales=[sale(1,2,2),sale(2,6,0)]
        for lock,expected in [(False,0),(True,2)]:
            values=allocate(sales,[purchase(4,4,40)],locked=lock)
            self.assertEqual(sum(r['report']['stock_qty'] for r in values.values()),expected)
        usage=allocate(sales,[purchase(1,1,10)])
        self.assertEqual([r['report']['stock_qty'] for r in usage.values()],[-1,0])
        self.assertEqual([r['report']['stock_amount'] for r in usage.values()],[-20,0])

    def test_no_posting_no_purchase_no_delivery(self):
        x=allocate([sale(1,7,0)],rate=None)[1]
        self.assertEqual(x['amount'],0)
        self.assertEqual(x['report']['so_delivered_qty'],0)
        self.assertEqual(x['report']['so_to_deliver_qty'],7)
        self.assertEqual(x['report']['qty_to_order'],7)
        self.assertIsNone(x['report']['unit_cost'])
        self.assertEqual(x['report']['so_delivered_amount'],0)
        self.assertTrue(x['warnings'])

    def test_zero_weight_and_degenerate_group(self):
        r=allocate([sale(1,0,0),sale(2,4,0)],[purchase()],[source(25)])
        self.assertEqual([line['amount'] for line in r.values()],[0,25])
        z=allocate([sale(1,0,0),sale(2,0,0)],[purchase()],[source(25)])
        self.assertEqual(sum(line['amount'] for line in z.values()),25)
        self.assertTrue(z[1]['warnings'])

    def test_project_share_full_quantity_currency_conversion(self):
        po=Obj(_fields={}, product_id=Obj(uom_id=Obj(factor=1)),uom=Obj(factor=12),
               product_qty=10,qty_received=5,id=3,order_id=Obj(id=9,currency_id=Obj(name='USD')),
               price_subtotal=1000,share=40)
        p=M._purchase_values(po,1,{3})
        self.assertEqual([p['ordered'],p['received'],p['full_ordered'],p['amount']], [48,24,120,1500])
        rows=allocate([sale(1,1,0),sale(2,3,1)],[p])
        self.assertEqual([line['report']['po_ordered_qty'] for line in rows.values()], [12,36])
        self.assertEqual([line['report']['po_ordered_amount'] for line in rows.values()], [375,1125])
        self.assertEqual([line['report']['po_received_qty'] for line in rows.values()], [6,18])

    def test_returns_origin_and_internal_moves(self):
        product=Obj(id=1,uom_id=Obj(factor=1))
        a,b=Obj(id=1),Obj(id=2)
        def move(s,qty,dest='customer',src='internal',origin=False):
            return Obj(product_id=product, sale_line_id=s, quantity=qty,
                       location_id=Obj(usage=src),location_dest_id=Obj(usage=dest),
                       origin_returned_move_id=origin,uom=product.uom_id)
        outbound=move(a,10)
        moves=[outbound,move(b,2),move(False,3,'internal','customer',outbound),
               move(a,14,'internal'),move(Obj(id=3),500)]
        self.assertEqual(M._so_move_totals(moves,{1:1,2:1,3:77}),{1:7,2:2})


class ExcelTest(unittest.TestCase):
    def values(self, n=2):
        sales=[sale(i, i+1, i % 2) for i in range(n)]
        rowdata=allocate(sales,[purchase()],[source(120.07)])
        lines=Rows()
        for i,row in rowdata.items():
            so=Obj(id=i+1,order_id=Obj(name='S00020'),name='Test item %d'%i,
                   product_id=Obj(id=10,name='=1+2',default_code='X1',uom_id=Obj(id=1)))
            obj=Obj(**M._line_values(i+1,so,row,False))
            obj.sale_line_id=so
            obj.uom_id=Obj(name='Units')
            obj.source_line_ids=Rows([Obj(analytic_line_id=Obj(id=1),po_line_id=Obj(id=12),journal_item_id=Obj(id=24))])
            obj.partner_ids=Rows([Obj(display_name='Supplier')])
            obj.report_purchase_ids=Rows([Obj(name='P003')])
            obj.move_ids=Rows([Obj(name='B005')])
            lines.append(obj)
        return lines

    def test_workbook_columns_formats_formulas_and_totals(self):
        data=workbook.render_lines_xlsx(self.values(),'SAR',{'direct':'Direct Cost'})
        with ZipFile(BytesIO(data)) as z:
            self.assertIsNone(z.testzip())
        book=openpyxl.load_workbook(BytesIO(data))
        self.assertEqual(book.sheetnames,['All SO Lines'])
        sheet=book.active
        self.assertEqual(sheet.max_column,39)
        self.assertEqual(sheet.freeze_panes,'A3')
        self.assertEqual({str(x) for x in sheet.merged_cells.ranges},{'H1:J1','L1:O1'})
        self.assertEqual(sheet['F3'].data_type,'s')
        self.assertIn('Test item 0',sheet['F3'].comment.text)
        self.assertEqual(sheet['I3'].value,0)
        self.assertEqual(sheet['J3'].value,'=H3-I3')
        self.assertEqual(sheet['T4'].value,'=L4*S4')
        self.assertEqual(sheet['U4'].value,'=I4*S4')
        self.assertEqual(sheet['AF5'].value,'=SUM(AF3:AF4)')
        self.assertIn('SAR',sheet['AF4'].number_format)
        v=openpyxl.load_workbook(BytesIO(data),data_only=True).active
        for col,expected in {'H':3,'I':1,'J':2,'L':8,'M':4,'T':80,'U':10,'AF':120.07,'AG':1,'AL':16}.items():
            self.assertAlmostEqual(v[col+'5'].value,expected)
        for addr in ('AC3','AD3','AE3','AF3'):
            self.assertIsNotNone(v[addr].value)

    def test_full_download_across_pages(self):
        rows=self.values(125)
        wizard=Obj(ensure_one=lambda:None,check_access=lambda op:None, dvz_pdc_ready=True,
                   dvz_pdc_issue=False,dvz_pdc_template_id=False,currency_id=Obj(name='SAR'),dvz_pdc_product_line_ids=rows,
                   dvz_pdc_display_count=len(rows),_name='dvz.delivery.cost.summary',id=3,
                   dvz_pdc_all_line_ids=rows.mapped('sale_line_id'),export_file=b'unchanged',
                   env={'dvz.delivery.cost.product.line':Obj(_fields={'category':Obj(selection=[('direct','Direct Cost')])})})
        wizard.write=lambda data:vars(wizard).update(data)
        result=M.action_dvz_pdc_export_lines(wizard)
        self.assertIn('field=dvz_pdc_xlsx&',result['url'])
        self.assertEqual(wizard.export_file,b'unchanged')
        self.assertEqual(wizard.dvz_pdc_xlsx_name,'All_SO_Lines.xlsx')
        sheet=openpyxl.load_workbook(BytesIO(base64.b64decode(wizard.dvz_pdc_xlsx)),data_only=True).active
        self.assertEqual(sheet['A127'].value,125)
        self.assertAlmostEqual(sheet['AF128'].value,120.07)
        self.assertEqual(sheet['F128'].value,'Total')
        self.assertAlmostEqual(sheet['H128'].value,7875)
        wizard.dvz_pdc_all_line_ids.pop()
        with self.assertRaises(ValueError):
            M.action_dvz_pdc_export_lines(wizard)

    def test_invalid_currency_and_empty_scope(self):
        with self.assertRaises(ValueError):
            workbook.render_lines_xlsx([], 'SAR', {})
        with self.assertRaises(ValueError):
            workbook.render_lines_xlsx(self.values(),'USD',{})


if __name__ == '__main__':
    unittest.main()
