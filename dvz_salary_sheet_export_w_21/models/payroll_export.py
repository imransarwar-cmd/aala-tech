from collections import defaultdict
import base64
import math
from urllib.parse import urlencode

from odoo import fields, models, _
from odoo.exceptions import AccessError, UserError

from .report_xlsx import make_workbook, rule_value, MAIN_RULES


def optional(record, name, default=None):
    if record and name in record._fields:
        return record[name]
    return default


class DvzSalaryExport(models.TransientModel):
    _name = 'dvz.salary.export'
    _description = 'Private Salary Sheet Download'
    _transient_max_hours = 1.0

    file_name = fields.Char(required=True, readonly=True)
    file_data = fields.Binary(required=True, readonly=True, attachment=False)


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    def _dvz_export_rate_per_sar(self, currency, company, on_date):
        """Read a configured historical rate; do not accept Odoo's missing-rate
        fallback of 1 or a rate first recorded after the payroll period.
        """
        if currency.name == 'SAR':
            return 1.0
        try:
            currencies = self.env['res.currency'].with_company(company).with_context(active_test=False)
            sar = currencies.search([('name', '=', 'SAR')], limit=1)
            if not sar:
                return None
            root_company = company.root_id
            rate_model = self.env['res.currency.rate'].with_company(root_company)
            for curr in (currency | sar):
                if curr == root_company.currency_id:
                    continue
                if not rate_model.search_count([
                    ('currency_id', '=', curr.id),
                    ('name', '<=', on_date),
                    ('company_id', 'in', [False, root_company.id]),
                    ('rate', '>', 0),
                ], limit=1):
                    return None
            rate = currencies._get_conversion_rate(sar, currency, company, on_date)
            return rate if rate > 0 and math.isfinite(rate) else None
        except AccessError:
            # Preserve export permissions; never use sudo for payroll reporting.
            return None

    def _dvz_export_salary_data(self):
        self.ensure_one()
        slip = self
        employee = slip.employee_id
        if not employee or not slip.date_from or not slip.date_to or slip.date_from > slip.date_to:
            raise UserError(_('Payslip %s has incomplete employee or payroll dates.') % slip.display_name)
        if slip.state in ('cancel', 'cancelled'):
            raise UserError(_('Remove cancelled payslip %s from the selection.') % slip.display_name)
        if not slip.line_ids:
            raise UserError(_('Compute payslip %s before exporting the salary sheet.') % slip.display_name)
        employee.check_access('read')
        slip.line_ids.check_access('read')
        slip.worked_days_line_ids.check_access('read')
        country = optional(employee, 'country_id')
        company = slip.company_id or employee.company_id
        native_currency = optional(slip, 'currency_id') or company.currency_id
        expected_currency = optional(employee, 'dvz_payroll_currency_id') or native_currency
        version = optional(slip, 'version_id') or optional(slip, 'contract_id')
        # Use the version on the payslip, not today's wage for past payrolls.
        wage = None
        joining = None
        if version:
            version.check_access('read')
            for field in ('wage', 'contract_wage'):
                if field in version._fields:
                    wage = version[field]
                    break
            joining = optional(version, 'contract_date_start') or optional(version, 'date_start')
        if not joining:
            joining = optional(employee, 'first_contract_date') or optional(employee, 'contract_date_start') or optional(employee, 'dvz_joining_date')
        if joining:
            joining = fields.Date.to_date(joining)
        rules = defaultdict(float)
        names = {}
        for line in slip.line_ids:
            code = (line.code or '').strip()
            if not code:
                # No guessed mapping: retain a visible unique identifier for uncoded lines.
                code = 'UNCODED_%s' % line.id
            code = code.upper()
            rules[code] += line.total or 0.0
            names.setdefault(code, line.name or code)
        days = defaultdict(float)
        for line in slip.worked_days_line_ids:
            if line.code:
                days[line.code] += line.number_of_days or 0.0
        rate = rule_value(rules, MAIN_RULES['Z'] if expected_currency.name == 'PKR' else ('CURRENCY_PER_SAR', 'DVZ_CURRENCY_PER_SAR'))
        if not rate or rate <= 0:
            rate = self._dvz_export_rate_per_sar(expected_currency, company, slip.date_to)
        # Stored FBR calculation result is read only when it has actually been configured.
        taxable_base = None
        if country and country.code == 'PK' and optional(slip, 'dvz_tax_year_id'):
            if 'dvz_medical_taxable' in slip._fields:
                taxable_base = slip.dvz_medical_taxable
            elif 'dvz_taxable' in slip._fields:
                taxable_base = slip.dvz_taxable
        return {
            'employee': employee.name, 'reference': slip.number or slip.name or str(slip.id),
            'country_code': country.code if country else '', 'country': country.name if country else 'Other',
            'company_id': company.id, 'company': company.name,
            'currency': expected_currency.name, 'native_currency': native_currency.name,
            'date_from': slip.date_from, 'date_to': slip.date_to,
            'joining': joining or None, 'wage': wage, 'taxable_base': taxable_base, 'rate_per_sar': rate,
            'rules': {k: round(v, 6) for k,v in rules.items()}, 'rule_names': names,
            'days': dict(days),
        }

    def action_dvz_export_salary_sheet(self):
        """Export selected computed payslips. Never compute or write payroll."""
        if not self:
            raise UserError(_('Select at least one computed payslip.'))
        if not (self.env.user.has_group('hr.group_hr_manager')
                or self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager')
                or self.env.user.has_group('base.group_system')):
            raise UserError(_('Only an authorized payroll manager may export the salary sheet.'))
        self.check_access('read')
        data = [slip._dvz_export_salary_data() for slip in self]
        workbook = make_workbook(data)
        ends = {d['date_to'] for d in data}
        suffix = next(iter(ends)).strftime('%b-%Y') if len(ends)==1 else 'Multiple-Periods'
        download = self.env['dvz.salary.export'].create({
            'file_name': 'Salary Sheet %s.xlsx' % suffix,
            'file_data': base64.b64encode(workbook),
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content?' + urlencode({
                'model': download._name, 'id': download.id, 'field': 'file_data',
                'filename_field': 'file_name', 'download': 'true',
            }),
            'target': 'download',
        }


class HrPayslipRun(models.Model):
    _inherit = 'hr.payslip.run'

    def action_dvz_export_salary_sheet(self):
        if not self:
            raise UserError(_('Select a payroll batch.'))
        self.check_access('read')
        if 'slip_ids' in self._fields:
            slips = self.mapped('slip_ids')
        elif 'payslip_ids' in self._fields:
            slips = self.mapped('payslip_ids')
        else:
            raise UserError(_('The installed payroll batch has no recognized payslip relation. Export from Employee Payslips instead.'))
        return slips.action_dvz_export_salary_sheet()
