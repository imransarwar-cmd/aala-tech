from odoo import api, fields, models, _
from lxml import etree


def _dvz_print_label(value):
    """Fix legacy mojibake in print labels, without modifying salary records."""
    return (value or "").replace("â€”", "-").replace("–", "-").replace("—", "-").replace("Â", "")


ROWS = {
 'SA': [('Salary','BASIC',False),('Sales Incentive','INCENTIVE',False),('Over Time','OT',False),('Lunch','LUNCH',True),('Loan / Advances','LOAN',True),('Other Deduction','OTHER_DED',True)],
 'PK': [('Basic Salary','BASIC',False),('Medical Allowance','MEDICAL',False),('House Rent Allowance','HRA',False),('Fuel and Travelling Allowance','FUEL',False),('Income Tax','TAX',True),('Lunch','LUNCH',True),('Loan / Advances','LOAN',True),('Other Deduction','OTHER_DED',True)]}
class Rule(models.Model):
    _inherit = 'hr.salary.rule'
    dvz_print_kind = fields.Selection([('earning','Payment'),('deduction','Deduction'),('summary','Exclude / summary')],string='Aala payslip treatment')
    dvz_print_bucket = fields.Selection([(k,k) for k in dict.fromkeys(r[1] for rows in ROWS.values() for r in rows)],string='Aala payslip row')

class Employee(models.Model):
    _inherit = 'hr.employee'
    dvz_joining_date = fields.Date(string='Payslip joining date')
    dvz_employment_status = fields.Char(string='Payslip employment status')

    dvz_payroll_currency_id = fields.Many2one('res.currency', compute='_compute_dvz_payroll_currency', string='Payroll Currency', groups='hr.group_hr_user')
    dvz_local_wage = fields.Monetary(currency_field='dvz_payroll_currency_id', compute='_compute_dvz_local_wage', inverse='_inverse_dvz_local_wage', string='Wage (Payroll Currency)', groups='hr.group_hr_user')

    def _dvz_currency(self):
        self.ensure_one()
        code = {'PK': 'PKR', 'SA': 'SAR'}.get(self.country_id.code)
        return (self.env['res.currency'].with_context(active_test=False).search([('name', '=', code)], limit=1) if code else False) or self.company_id.currency_id

    @api.depends('country_id', 'company_id.currency_id')
    def _compute_dvz_payroll_currency(self):
        for employee in self:
            employee.dvz_payroll_currency_id = employee._dvz_currency()

    def _dvz_wage_record(self):
        self.ensure_one()
        if 'wage' in self._fields:
            return self
        for key in ('version_id', 'current_version_id', 'contract_id'):
            if key in self._fields and self[key] and 'wage' in self[key]._fields:
                return self[key]
        return False

    @api.depends(lambda self: ['country_id', 'company_id.currency_id'] + (['wage'] if 'wage' in self._fields else []))
    def _compute_dvz_local_wage(self):
        for employee in self:
            record = employee._dvz_wage_record()
            employee.dvz_local_wage = record.wage if record else 0.0

    def _inverse_dvz_local_wage(self):
        for employee in self:
            record = employee._dvz_wage_record()
            if record:
                record.wage = employee.dvz_local_wage

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form' and {'dvz_payroll_currency_id', 'dvz_local_wage'}.issubset(self._fields):
            # Keep native wage and currency fields available to other view expressions.
            for node in arch.xpath("//field[@name='wage'][not(ancestor::field)]"):
                if node.get('invisible') in ('1', 'True'):
                    continue
                local = etree.Element('field', name='dvz_local_wage', id='dvz_local_wage_display', groups='hr.group_hr_user')
                for key in ('readonly', 'invisible', 'required'):
                    if node.get(key) is not None:
                        local.set(key, node.get(key))
                node.addnext(local)
                if not arch.xpath("//field[@name='dvz_payroll_currency_id'][not(ancestor::field)]"):
                    local.addprevious(etree.Element('field', name='dvz_payroll_currency_id', invisible='1', groups='hr.group_hr_user'))
                node.set('invisible', '1')
                for label in arch.xpath("//label[@for='wage']"):
                    label.set('for', 'dvz_local_wage_display')
                break
        return arch, view

class Payslip(models.Model):
    _inherit = 'hr.payslip'

    def dvz_report_joining_date(self):
        self.ensure_one()
        date = self.employee_id.dvz_joining_date
        if not date:
            for key in ('version_id', 'contract_id'):
                if key in self._fields and self[key]:
                    rec = self[key]
                    for field in ('contract_date_start', 'date_start'):
                        if field in rec._fields and rec[field]:
                            date = rec[field]
                            break
                    if date:
                        break
        return date.strftime('%d-%b-%y') if date else ''

    def dvz_report_data(self):
        self.ensure_one()
        company = self.company_id
        country = self.employee_id.country_id.code or ''
        currency = self.employee_id._dvz_currency()
        source = company.currency_id
        date = self.date_to or fields.Date.context_today(self)
        def convert(amount):
            return currency.round(amount)
        rows = [{'label': _dvz_print_label(label), 'code': code, 'ded': ded, 'amount': 0.0} for label, code, ded in ROWS.get(country, [])]
        lookup = {r['code']: r for r in rows}
        aliases = {'DVZ_FBR':'TAX', 'DVZ_FUEL':'FUEL', 'DVZ_OT':'OT', 'DVZ_INCENTIVE':'INCENTIVE', 'DVZ_ADVANCE':'LOAN'}
        net_lines = self.line_ids.filtered(lambda l: (l.code or '').upper() == 'NET')
        has_basic = any((l.code or '').upper() == 'BASIC' for l in self.line_ids)
        for line in self.line_ids:
            code = (line.code or '').upper()
            rule = line.salary_rule_id
            kind = rule.dvz_print_kind
            if code == 'NET' or kind == 'summary' or (not kind and code in ('TOTAL','TOTALDED')) or (not kind and code == 'GROSS' and has_basic):
                continue
            if currency.is_zero(line.total):
                continue
            bucket = rule.dvz_print_bucket or aliases.get(code, code)
            row = lookup.get(bucket)
            ded = kind == 'deduction' if kind else (row['ded'] if row else line.total < 0)
            if row is None or row['ded'] != ded:
                row = {'label': _dvz_print_label(line.name), 'code': code, 'ded': ded, 'amount': 0.0}
                rows.append(row)
            row['amount'] += abs(line.total) if ded else line.total
        for row in rows:
            row['amount'] = convert(row['amount'])
        gross = sum(r['amount'] for r in rows if not r['ded'])
        deductions = sum(r['amount'] for r in rows if r['ded'])
        net = convert(net_lines.total) if len(net_lines) == 1 else gross - deductions
        return {'country':country,'rows':rows,'gross':gross,'deductions':deductions,'net':net,'currency':currency}
