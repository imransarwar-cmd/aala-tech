"""Offline checks for the companion. Run with python3 -m unittest discover -s tests.
These fixtures exercise the Python methods and XML. They do not load an Odoo database.
"""
import ast
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace as Obj
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'models' / 'order_lines.py'
TREE = ast.parse(SRC.read_text())
METHODS = {}
for node in TREE.body:
    if isinstance(node, ast.ClassDef):
        for method in node.body:
            if isinstance(method, ast.FunctionDef):
                method.decorator_list = []
                ns = dict(defaultdict=defaultdict, _header_account=lambda o: o.account,
                          AccessError=PermissionError, UserError=ValueError,
                          _=lambda text, **kw: text % kw if kw else text)
                exec(compile(ast.Module(body=[method], type_ignores=[]), str(SRC), 'exec'), ns)
                METHODS[method.name] = ns[method.name]


class Env(dict):
    def ref(self, key):
        assert key == 'dvz_project_so_lines.view_dvz_pdc_line_details'
        return Obj(id=711)


class Rows(list):
    def __init__(self, items=(), env=None):
        super().__init__(items)
        self.env = env
        self.visible = True

    def __getattr__(self, name):
        if name in METHODS:
            return METHODS[name].__get__(self)
        if len(self) == 1:
            return getattr(self[0], name)
        raise AttributeError(name)

    @property
    def ids(self):
        return [i.id for i in self]

    def browse(self, ids):
        return self.filtered(lambda rec: rec.id in ids)

    def __and__(self, other):
        return self.browse(other.ids)

    def filtered(self, fun):
        return Rows(filter(fun, self), self.env)

    def sorted(self, key):
        return Rows(sorted(self, key=key), self.env)

    def mapped(self, name):
        return Rows({getattr(row, name).id: getattr(row, name) for row in self}.values(), self.env)

    def ensure_one(self):
        if len(self) != 1:
            raise ValueError('expected one row')

    def has_access(self, op):
        assert op == 'read'
        return self.visible

    def check_access(self, op):
        if not self.has_access(op):
            raise PermissionError

    def search(self, domain, order=None):
        assert self.visible
        # The fixtures implement the simple AND clauses. For moves the
        # remaining OR conditions are independently checked by the method.
        def eligible(row):
            for item in domain:
                if item == '|':
                    break
                name, op, expected = item
                value = getattr(row, name)
                value = getattr(value, 'id', value)
                if op == 'in' and value not in expected:
                    return False
                if op == '=' and value != expected:
                    return False
                if op == '!=' and value == expected:
                    return False
            return True
        res = self.filtered(eligible)
        if order == 'order_id, sequence, id':
            res = res.sorted(lambda row: (row.order_id.id, row.sequence, row.id))
        elif order == 'date_done, id':
            res = res.sorted(lambda row: (row.date_done, row.id))
        else:
            assert order is None
        return res


class DetailChecks(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.company = Obj(id=1)
        self.other = Obj(id=2)
        self.env.companies = [self.company]
        for model in ('sale.order', 'sale.order.line', 'stock.picking', 'stock.move'):
            self.env[model] = Rows(env=self.env)
        self.order = self.add_order()
        self.product = Obj(id=200, type='consu')

    def add_order(self, state='sale', account=10, company=None):
        model = self.env['sale.order']
        order = Obj(id=len(model) + 1, name='SO%d' % (len(model) + 1),
                    state=state, account=account, company_id=company or self.company,
                    order_line=Rows(), check_access=lambda op: op == 'read')
        model.append(order)
        return order

    def add_line(self, q=10, d=0, order=None, seq=10, display=False, payment=False, service=False):
        order = order or self.order
        model = self.env['sale.order.line']
        line = Obj(id=len(model) + 1, order_id=order, sequence=seq, company_id=order.company_id,
                   display_type=display, is_downpayment=payment, product_uom_qty=q, qty_delivered=d,
                   product_id=False if display else Obj(type='service') if service else self.product)
        line._origin = line
        order.order_line.append(line)
        model.append(line)
        return line

    def get_rows(self, selected=None, scope=None):
        w = Obj(company_id=self.company, account_id=10, sale_order_id=Rows([selected]) if selected else False,
                order_ids=self.env['sale.order'] if scope is None else Rows(scope))
        Rows([w], self.env)._compute_dvz_pdc_lines()
        return w

    def test_exact_rows_and_order(self):
        a = self.add_line(26, 26, seq=2)
        b = self.add_line(26, 0, seq=2)
        c = self.add_line(1, 0, seq=1, service=True)
        for kind in ['line_section', 'line_subsection', 'line_note']:
            self.add_line(0, 0, display=kind)
        self.add_line(0, 0, payment=True)
        self.add_line().product_id = False
        w = self.get_rows()
        r = w.dvz_pdc_all_line_ids
        self.assertEqual((w.dvz_pdc_row_count, w.dvz_pdc_item_count), (3, 3))
        self.assertEqual(r.ids, [c.id, a.id, b.id])
        r._compute_dvz_pdc_number()
        r._compute_dvz_pdc_quantities()
        self.assertEqual([x.dvz_pdc_number for x in r], list(range(1, 4)))
        self.assertEqual([x.dvz_pdc_kind for x in r],
                         ['Service','Item','Item'])
        self.assertEqual([x.dvz_pdc_remaining for x in r], [1,0,26])

    def test_quantities_use_so_line(self):
        for q, d in [(2, 0), (5, 2.5), (1, 1.5), (6, 6), (1, 0.5)]:
            self.add_line(q, d, service=q == 1)
        r = self.get_rows().dvz_pdc_all_line_ids
        r._compute_dvz_pdc_quantities()
        self.assertEqual([x.dvz_pdc_remaining for x in r], [2, 2.5, -0.5, 0, 0.5])
        self.assertEqual([x.qty_delivered for x in r], [0, 2.5, 1.5, 6, 0.5])

    def test_order_filter_and_boundaries(self):
        self.add_line()
        second = self.add_order()
        self.add_line(order=second)
        for o in (self.add_order(account=11), self.add_order(company=self.other),
                  self.add_order(state='draft'), self.add_order(state='cancel')):
            self.add_line(order=o)
        r = self.get_rows().dvz_pdc_all_line_ids
        self.assertEqual(r.ids, [1, 2])
        r._compute_dvz_pdc_number()
        self.assertEqual([line.dvz_pdc_number for line in r], [1, 1])
        self.assertEqual(self.get_rows(second).dvz_pdc_all_line_ids.ids, [2])
        self.assertFalse(self.get_rows(second, [self.order]).dvz_pdc_all_line_ids)
        self.assertFalse(self.get_rows(scope=[]).dvz_pdc_all_line_ids)
        self.env['sale.order.line'].visible = False
        self.assertEqual(self.get_rows().dvz_pdc_row_count, 0)

    def test_full_set_across_pages(self):
        for _ in range(213):
            self.add_line(1, 0)
        r = self.get_rows().dvz_pdc_all_line_ids
        self.assertEqual(len(r), 213)
        Rows(r[200:], self.env)._compute_dvz_pdc_number()
        self.assertEqual(r[-1].dvz_pdc_number, 213)

    def transfer(self, no, link, reverse=False, origin=None, state='done', internal=False):
        p = Obj(id=no, name='WH/%d' % no, state='done', date_done=no, company_id=self.company)
        if no not in self.env['stock.picking'].ids:
            self.env['stock.picking'].append(p)
        mv = Obj(sale_line_id=link, origin_returned_move_id=origin, state=state,
                 company_id=self.company, picking_id=p,
                 location_id=Obj(usage='customer' if reverse else 'internal'),
                 location_dest_id=Obj(usage='internal' if reverse or internal else 'customer'))
        self.env['stock.move'].append(mv)
        return mv

    def test_exact_delivery_references_and_returns(self):
        a = self.add_line(10, 8)
        b = self.add_line(10, 4)
        self.add_line()
        m = self.transfer(1, a)
        self.transfer(1, a)
        self.transfer(2, b)
        self.transfer(3, False, reverse=True, origin=m)
        self.transfer(4, a, internal=True)
        self.transfer(5, a, state='assigned')
        self.transfer(6, False)
        r = self.get_rows().dvz_pdc_all_line_ids
        r._compute_dvz_pdc_delivery_refs()
        self.assertEqual([x.dvz_pdc_delivery_refs for x in r], ['WH/1, WH/3', 'WH/2', False])
        self.assertEqual(r.browse([a.id]).action_dvz_pdc_open_transfers()['domain'], [('id','in',[1,3])])
        self.assertEqual(r.browse([b.id]).action_dvz_pdc_open_transfers()['res_id'], 2)
        self.assertEqual(a.qty_delivered, 8)
        self.env['stock.move'].visible = False
        r._compute_dvz_pdc_delivery_refs()
        self.assertTrue(all(not x.dvz_pdc_delivery_refs for x in r))

    def test_details_target_and_access(self):
        self.add_line()
        self.add_line()
        rows = self.get_rows().dvz_pdc_all_line_ids
        rows._compute_dvz_pdc_number()
        r = rows.browse([2])
        action = r.action_dvz_pdc_line_details()
        self.assertEqual(action['target'], 'new')
        self.assertEqual(action['res_model'], 'sale.order.line')
        self.assertEqual(action['res_id'], 2)
        self.assertEqual(action['views'], [(711,'form')])
        self.assertEqual(action['name'], 'SO1 / Line 2')
        self.assertFalse(any(action['context'][k] for k in ('create','edit','delete','duplicate')))
        with self.assertRaises(ValueError):
            rows.action_dvz_pdc_line_details()
        r.visible = False
        with self.assertRaises(PermissionError):
            r.action_dvz_pdc_line_details()
        r.visible = True
        self.env.companies = [self.other]
        with self.assertRaises(PermissionError):
            r.action_dvz_pdc_line_details()

    def test_view_isolation(self):
        m = ast.literal_eval((ROOT / '__manifest__.py').read_text())
        self.assertIn('dvz_project_delivery_cost', m['depends'])
        self.assertEqual(m['data'], ['security/ir.model.access.csv', 'security/template_rules.xml',
                                     'views/export_template.xml', 'views/line_details.xml', 'views/all_so_lines.xml'])
        form, tab = [ET.parse(ROOT / name) for name in m['data'] if name in ('views/line_details.xml', 'views/all_so_lines.xml')]
        self.assertEqual(tab.find(".//field[@name='inherit_id']").get('ref'),
                         'dvz_project_delivery_cost.actual_cost_summary_form')
        self.assertEqual([x.get('position') for x in tab.iter('xpath')], ['inside'])
        self.assertEqual([p.get('string') for p in tab.iter('page')], ['All SO Lines'])
        for view in [form.find('.//form'),tab.find('.//list')]:
            for attr in ('create','edit','delete'):
                self.assertEqual(view.get(attr),'0')
        for field in ['allowed_uom_ids','product_uom_id','product_uom_qty','qty_delivered',
                      'dvz_pdc_remaining','dvz_pdc_number','name','dvz_pdc_delivery_refs']:
            self.assertIsNotNone(form.find(".//field[@name='%s']" % field))
        visible = [f for f in tab.find('.//list').findall('field') if not f.get('column_invisible')]
        self.assertEqual(len(visible), 25)
        self.assertEqual(sum(f.get('optional') == 'show' for f in visible), 16)
        self.assertEqual(sum(f.get('optional') == 'hide' for f in visible), 9)
        self.assertEqual([b.get('name') for b in tab.iter('button')],
                         ['action_dvz_pdc_new_template', 'action_dvz_pdc_edit_template',
                          'action_dvz_pdc_export_lines', 'action_dvz_pdc_line_details'])
        forbidden = {'write','unlink','sudo','create','report_action','action_export','action_refresh'}
        self.assertFalse(forbidden & {n.attr for n in ast.walk(TREE) if isinstance(n, ast.Attribute)})
        self.assertFalse(forbidden & set(METHODS))


if __name__ == '__main__':
    unittest.main()
