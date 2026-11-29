from odoo import fields, models, _
from odoo.exceptions import UserError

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

class Payslip(models.Model):
    _inherit = 'hr.payslip'

    def dvz_report_data(self):
        self.ensure_one()
        company = self.company_id
        country = self.employee_id.country_id.code
        if country not in ROWS:
            raise UserError(_('Set Country on the employee form to Saudi Arabia or Pakistan.'))
        currency = company.currency_id
        expected = 'SAR' if country == 'SA' else 'PKR'
        if currency.name != expected:
            raise UserError(_('Company currency must be %s for this payslip format.') % expected)
        rows = [{'label':label,'code':code,'ded':ded,'amount':0.0} for label,code,ded in ROWS[country]]
        lookup = {r['code']:r for r in rows}
        net_lines = self.line_ids.filtered(lambda l: l.code.upper() == 'NET')
        if len(net_lines) != 1:
            raise UserError(_('Exactly one NET salary rule line is required.'))
        for line in self.line_ids:
            code = line.code.upper()
            rule = line.salary_rule_id
            kind = rule.dvz_print_kind
            if code == 'NET' or kind == 'summary' or (not kind and code in ('GROSS','TOTAL','TOTALDED')):
                continue
            if currency.is_zero(line.total):
                continue
            bucket = rule.dvz_print_bucket or code
            row = lookup.get(bucket)
            if row is None:
                if not kind:
                    raise UserError(_('Classify salary rule %s for the Aala payslip report.') % line.name)
                row = {'label':line.name,'code':code,'ded':kind=='deduction','amount':0.0}
                rows.append(row)
            if kind and row['ded'] != (kind == 'deduction'):
                raise UserError(_('Conflicting payslip classification for %s.') % line.name)
            row['amount'] += abs(line.total) if row['ded'] else line.total
        gross = sum(r['amount'] for r in rows if not r['ded'])
        deductions = sum(r['amount'] for r in rows if r['ded'])
        net = net_lines.total
        if not currency.is_zero(gross-deductions-net):
            raise UserError(_('Printed payments less deductions do not match NET. Check salary rule mappings.'))
        return {'country':country,'rows':rows,'gross':gross,'deductions':deductions,'net':net,'currency':currency}
