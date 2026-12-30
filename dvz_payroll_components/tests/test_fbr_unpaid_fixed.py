"""Offline regression checks for both tax paths and the surgical view migration.

These execute the shipped calculation methods using small test doubles, not an
Odoo registry. A staging Compute Sheet and view upgrade are still required.
"""
import ast
from datetime import date
from decimal import Decimal
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from lxml import etree


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('dvz_tax_math', ROOT / 'models/tax_math.py')
math = importlib.util.module_from_spec(spec)
spec.loader.exec_module(math)


class FakeError(Exception):
    pass


def method(file, name, **extra):
    tree = ast.parse((ROOT / file).read_text())
    methods = [node for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(methods) == 1, (file, name)
    node = methods[0]
    node.decorator_list = []
    ns = dict(vars(math), _=lambda value: value, UserError=FakeError,
              ValidationError=FakeError,
              dvz_employee_version_wage=lambda *args, **kwargs: 30000,
              **extra)
    exec(compile(ast.Module(body=[node], type_ignores=[]), file, 'exec'), ns)
    return ns[name]


class Records(list):
    def sorted(self, key):
        return Records(sorted(self, key=key))


class Employee(SimpleNamespace):
    def ensure_one(self):
        pass

    def sudo(self):
        return self

    _dvz_fixed_fbr_amount = method('models/payroll.py', '_dvz_fixed_fbr_amount')


class Slip:
    # Synthetic 10% tax used to exercise the calculation, not FBR rates.
    year = SimpleNamespace(id=1, date_to=date(2026, 11, 30),
                           _get_brackets=lambda: [(0, None, 0, 10)])

    def __init__(self, absent=1, fixed=None):
        self.state = 'draft'
        self.date_from, self.date_to = date(2026, 11, 1), date(2026, 11, 30)
        self.dvz_days_synced = True
        self._fields = {}
        self.employee_id = Employee(
            country_id=SimpleNamespace(code='PK'),
            dvz_fbr_tax_method='fixed' if fixed is not None else 'automatic',
            dvz_fbr_fixed_monthly_tax=fixed or 0,
            dvz_pf_enabled=False, dvz_pf_after_probation=True,
            dvz_probation_status='confirmed', dvz_pf_percent=5,
            dvz_medical_divisor=1.1, dvz_medical_divisor_enabled=False)
        self.worked_days_line_ids = [
            SimpleNamespace(code=code, number_of_days=days)
            for code, days in [('PRESENT', 20 - absent), ('ANNUAL', 1),
                               ('WEEKENDS', 8), ('PUBLIC_HOLIDAY', 1),
                               ('ABSENT', absent)]]
        self.dvz_monthly_component_ids = Records()
        self.dvz_opening_paid_salary = self.dvz_opening_exempt_salary = 0
        self.dvz_ytd_taxable_prior = self.dvz_opening_tax_withheld = 0
        self.dvz_ytd_withheld_prior = 0
        self.dvz_remaining_periods = 1
        self.env = {
            'dvz.fbr.tax.year': SimpleNamespace(search=lambda *args, **kw: self.year),
            'dvz.payroll.component': SimpleNamespace(search=lambda *args, **kw: []),
        }
        self.inputs = {}
        self.values = {}

    def __iter__(self):
        yield self

    def ensure_one(self):
        pass

    def write(self, vals):
        self.values.update(vals)

    def _dvz_input_amounts(self):
        return self.inputs.copy()

    def _dvz_put_input(self, code, amount, title):
        # Existing Odoo hook upserts/removes the single DVZ_FBR input.
        if amount:
            self.inputs[code] = amount
        else:
            self.inputs.pop(code, None)

    _dvz_fbr_paid_basic = method('models/payslip_integration.py', '_dvz_fbr_paid_basic')
    _dvz_calculate_employee_fbr = method('models/payslip_integration.py', '_dvz_calculate_employee_fbr')
    action_dvz_calculate = method(
        'models/native_inputs.py', 'action_dvz_calculate',
        OPENING={'DVZ_OPEN_PAID_SALARY': 'dvz_opening_paid_salary',
                 'DVZ_OPEN_EXEMPT_SALARY': 'dvz_opening_exempt_salary',
                 'DVZ_OPEN_WITHHELD': 'dvz_opening_tax_withheld',
                 'DVZ_YTD_TAXABLE': 'dvz_ytd_taxable_prior',
                 'DVZ_YTD_WITHHELD': 'dvz_ytd_withheld_prior',
                 'DVZ_REMAINING_PERIODS': 'dvz_remaining_periods'},
        NON_MONETARY=set(), CODE_ALIASES={})


class TestFbrUnpaidFixed(unittest.TestCase):
    def test_30_day_example(self):
        self.assertEqual(math.salary_after_unpaid_leave(30000, 30, 1), Decimal('29000.00'))

    def test_31_day_example(self):
        self.assertEqual(math.salary_after_unpaid_leave(30000, 31, 1), Decimal('29032.26'))

    def test_fractional_absence(self):
        self.assertEqual(math.salary_after_unpaid_leave(30000, 30, .5), Decimal('29500.00'))

    def test_no_absence_full_salary(self):
        self.assertEqual(math.salary_after_unpaid_leave(30000, 30, 0), Decimal('30000.00'))

    def test_full_period_absence(self):
        self.assertEqual(math.salary_after_unpaid_leave(30000, 30, 30), Decimal('0.00'))

    def test_invalid_days_rejected(self):
        for days in (-1, 31, float('nan')):
            with self.subTest(days=days), self.assertRaises(ValueError):
                math.salary_after_unpaid_leave(30000, 30, days)

    def test_automatic_tax_on_reduced_salary_both_paths(self):
        for fn in ('_dvz_calculate_employee_fbr', 'action_dvz_calculate'):
            with self.subTest(path=fn):
                slip = Slip()
                getattr(slip, fn)()
                self.assertEqual(slip.values['dvz_full_basic'], 30000)
                self.assertEqual(slip.values['dvz_prorated_basic'], 29000)
                self.assertEqual(slip.values['dvz_taxable'], 29000)
                self.assertEqual(slip.values['dvz_tax_amount'], 2900)
                self.assertEqual(slip.inputs, {'DVZ_FBR': Decimal('2900.00')})

    def test_fixed_overrides_and_recompute_does_not_duplicate(self):
        for fn in ('_dvz_calculate_employee_fbr', 'action_dvz_calculate'):
            with self.subTest(path=fn):
                slip = Slip(fixed=500)
                getattr(slip, fn)()
                getattr(slip, fn)()
                self.assertEqual(slip.values['dvz_taxable'], 29000)
                self.assertEqual(slip.values['dvz_annual_tax'], 2900)
                self.assertEqual(slip.values['dvz_tax_amount'], 500)
                self.assertEqual(slip.inputs, {'DVZ_FBR': Decimal('500.00')})
                self.assertEqual(slip.values['dvz_net'], 28500)
                slip.employee_id.dvz_fbr_tax_method = 'automatic'
                getattr(slip, fn)()
                self.assertEqual(slip.inputs, {'DVZ_FBR': Decimal('2900.00')})

    def test_weekends_and_paid_leave_not_deducted(self):
        slip = Slip(absent=0)
        slip._dvz_calculate_employee_fbr()
        self.assertEqual(slip.values['dvz_taxable'], 30000)

    def test_missing_checkins_not_treated_as_unpaid_absence(self):
        slip = Slip()
        slip.worked_days_line_ids[0].number_of_days = 10
        slip._dvz_calculate_employee_fbr()
        self.assertEqual(slip.values['dvz_taxable'], 29000)

    def test_requires_synchronized_attendance(self):
        slip = Slip()
        slip.dvz_days_synced = False
        with self.assertRaises(FakeError):
            slip._dvz_calculate_employee_fbr()

    def test_onchange_fixed_mode_before_entering_amount(self):
        emp = Slip().employee_id
        self.assertIsNone(emp._dvz_fixed_fbr_amount(for_preview=True))
        emp.dvz_fbr_tax_method = 'fixed'
        self.assertEqual(emp._dvz_fixed_fbr_amount(for_preview=True), Decimal('0.00'))
        # Actual payroll must still reject invalid, incomplete fixed settings.
        with self.assertRaises(FakeError):
            emp._dvz_fixed_fbr_amount()
        emp.dvz_fbr_fixed_monthly_tax = 500
        self.assertEqual(emp._dvz_fixed_fbr_amount(for_preview=True), Decimal('500.00'))
        self.assertEqual(emp._dvz_fixed_fbr_amount(), Decimal('500.00'))
        emp.dvz_fbr_tax_method = 'automatic'
        self.assertIsNone(emp._dvz_fixed_fbr_amount(for_preview=True))

    def test_employee_profile_preview_onchange_recomputes_without_error(self):
        emp = Slip().employee_id
        # The onchange recomputes the profile fields rather than saving the record.
        employees = Records([emp])
        employees.env = {'dvz.fbr.tax.year': SimpleNamespace(search=lambda *args, **kw: False)}
        compute = method('models/payroll.py', '_compute_dvz_fbr_annual_preview',
                         fields=SimpleNamespace(Date=SimpleNamespace(
                             context_today=lambda employee: date(2026, 11, 30))))
        emp.dvz_fbr_tax_method = 'fixed'
        emp.dvz_fbr_fixed_monthly_tax = 0
        compute(employees)
        self.assertEqual(emp.dvz_fbr_monthly_tax_preview, 0)
        emp.dvz_fbr_fixed_monthly_tax = 750
        compute(employees)
        self.assertEqual(emp.dvz_fbr_monthly_tax_preview, 750)

    def test_fixed_preview_while_editing_invalid_amount(self):
        emp = Slip(fixed=500).employee_id
        for amount in (0, -1, float('nan'), float('inf')):
            with self.subTest(amount=amount):
                emp.dvz_fbr_fixed_monthly_tax = amount
                self.assertEqual(emp._dvz_fixed_fbr_amount(for_preview=True), Decimal('0.00'))
                with self.assertRaises(FakeError):
                    emp._dvz_fixed_fbr_amount()

    def test_non_pk_no_fixed_override(self):
        emp = Slip(fixed=500).employee_id
        emp.country_id.code = 'SA'
        self.assertIsNone(emp._dvz_fixed_fbr_amount())

    def test_invalid_fixed_rejected(self):
        for amount in (0, -5, float('inf'), float('nan')):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                math.fbr_withholding_override(100, amount)

    def test_view_only_new_fields_in_existing_fbr_page(self):
        xml = etree.parse(str(ROOT / 'views/payroll_views.xml'))
        page = xml.xpath("//page[@name='dvz_payroll_fbr_page']")[0]
        self.assertEqual(page.get('invisible'), "dvz_nationality_code != 'PK'")
        self.assertEqual(len(page.xpath(".//field[@name='dvz_fbr_tax_method']")), 1)
        self.assertEqual(len(page.xpath(".//field[@name='dvz_fbr_fixed_monthly_tax']")), 1)
        tree = ast.parse((ROOT / 'tools/employee_benefits_source.py').read_text())
        fallback = etree.fromstring(ast.literal_eval(tree.body[1].value).encode())
        p2 = fallback.xpath("//page[@name='dvz_payroll_fbr_page']")[0]
        self.assertEqual(len(p2.xpath(".//field[@name='dvz_fbr_fixed_monthly_tax']")), 1)


    def test_existing_view_migration_preserves_other_tabs(self):
        # A generated integrated view from the previous release.
        class View:
            active = True
            def __init__(self, arch):
                self.arch_db = arch
                self.writes = 0
            def with_context(self, **kw):
                return self
            def write(self, vals):
                self.writes += 1
                for key, value in vals.items():
                    setattr(self, key, value)

        arch = """<data><xpath expr="//page[@name='payroll']" position="replace">
          <page name="payroll"><notebook>
            <page name="contract"><field name="wage"/></page>
            <page name="dvz_payroll_fbr_page" invisible="dvz_nationality_code != 'PK'">
              <field name="dvz_nationality_code" invisible="1"/>
              <group string="Monthly Tax Calculation (Preview)"><field name="dvz_fbr_monthly_tax_preview"/></group>
            </page>
            <page name="benefits"><field name="dvz_component_ids"/></page>
          </notebook></page>
        </xpath></data>"""
        integrated, standalone = View(arch), View('<data/>')
        def ref(xmlid, **kw):
            return integrated if xmlid.endswith('integrated_tabs') else standalone
        fake_api = SimpleNamespace(Environment=lambda *args: SimpleNamespace(ref=ref))
        migrate = method('migrations/19.0.3.28.3/post-migrate.py', 'migrate',
                         etree=etree, api=fake_api, SUPERUSER_ID=1)
        migrate(None, '19.0.3.28.2')
        migrate(None, '19.0.3.28.2')
        self.assertEqual(integrated.writes, 1)
        self.assertFalse(standalone.active)
        before, after = [etree.fromstring(x.encode(), parser=etree.XMLParser(remove_blank_text=True))
                         for x in (arch, integrated.arch_db)]
        added = after.xpath("//group[@string='FBR Tax Deduction']")
        self.assertEqual(len(added), 1)
        added[0].getparent().remove(added[0])
        self.assertEqual(etree.tostring(before), etree.tostring(after))


if __name__ == '__main__':
    unittest.main()
