"""Standalone tests for edition-aware Payroll page organization."""
import importlib.util
from pathlib import Path
import unittest
from lxml import etree

root = Path(__file__).resolve().parents[1]
path = root / 'tools' / 'merge_employee_payroll_tabs.py'
spec = importlib.util.spec_from_file_location('dvz_tab_layout', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
from_source = root / 'tools' / 'employee_benefits_source.py'
spec2 = importlib.util.spec_from_file_location('dvz_tab_source', from_source)
mod2 = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(mod2)


class PayrollLayoutTests(unittest.TestCase):
    def test_keeps_native_fields_and_seven_tabs(self):
        form = '''<form><sheet><notebook>
          <page name="general" string="Work"/>
          <page name="payroll" string="Payroll"><group string="Contract Overview">
          <field name="wage"/><field name="structure_type_id"/></group></page>
          <page name="detail" string="Payslip Details"/>
          </notebook></sheet></form>'''
        arch, hide = mod.make_merge_arch(mod2.ORIGINAL_BENEFITS_ARCH, form)
        node = etree.fromstring(arch.encode())
        self.assertEqual(node.get('position'), 'replace')
        self.assertEqual([x.get('string') for x in node.xpath('./page/notebook/page')],
            ['Salary & Probation', 'Salary Reviews', 'Allowances', 'FBR Tax',
             'Deductions', 'Odoo Contract', 'Salary History'])
        self.assertTrue(node.xpath('./page/notebook/page[@name="dvz_native_contract_page"]//field[@name="wage"]'))
        self.assertTrue(node.xpath('./page/notebook/page[@name="dvz_native_contract_page"]//field[@name="structure_type_id"]'))
        self.assertIn('invisible', hide)

    def test_missing_native_payroll_raises(self):
        with self.assertRaises(ValueError):
            mod.make_merge_arch(mod2.ORIGINAL_BENEFITS_ARCH, '<form><sheet><notebook/></sheet></form>')

    def test_no_duplicate_contract_page_on_rerun(self):
        form = '''<form><sheet><notebook><page name="payroll" string="Payroll">
        <notebook name="dvz_payroll_organized_notebook"><page name="dvz_native_contract_page" string="Odoo Contract">
        <field name="wage"/></page></notebook></page></notebook></sheet></form>'''
        arch, _ = mod.make_merge_arch(mod2.ORIGINAL_BENEFITS_ARCH, form)
        node = etree.fromstring(arch.encode())
        self.assertEqual(len(node.xpath('.//field[@name="wage"]')), 1)

if __name__ == '__main__':
    unittest.main()
