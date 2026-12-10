# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class DvzEmployeeFbrOpening(models.Model):
    """One employee tax opening record per Pakistan FBR tax year.

    Saved independently of payslip inputs. This is a carried-forward salary/tax
    summary, not a new payslip, payment or tax deposit.
    """
    _name = 'dvz.employee.fbr.opening'
    _description = 'Employee FBR Opening Balances'
    _order = 'tax_year_id desc, id desc'
    _rec_name = 'tax_year_id'

    employee_id = fields.Many2one('hr.employee', required=True, ondelete='cascade', index=True)
    tax_year_id = fields.Many2one('dvz.fbr.tax.year', string='FBR Tax Year', required=True, ondelete='restrict', index=True)
    opening_paid_salary = fields.Float(string='Opening Paid Salary (PKR)', digits=(16, 2), required=True, default=0.0,
        help='Salary already paid in this tax year, before the first payslip calculated using this addon.')
    opening_exempt_salary = fields.Float(string='Opening Exempt Salary (PKR)', digits=(16, 2), default=0.0,
        help='Only legally eligible exemptions within the opening paid salary.')
    opening_tax_liability = fields.Float(string='Opening Tax Liability (PKR)', digits=(16, 2), default=0.0,
        help='Historical tax assessment for reconciliation; not deducted from salary again.')
    opening_tax_withheld = fields.Float(string='Opening Tax Withheld (PKR)', digits=(16, 2), default=0.0,
        help='Tax already deducted from earlier payslips. Used to reduce the remaining withholding.')
    note = fields.Char(string='Opening Source / Reference')
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('dvz_employee_tax_year_unique', 'unique(employee_id, tax_year_id)',
         'Only one FBR opening balance per employee and tax year is allowed.'),
    ]

    @api.constrains('opening_paid_salary','opening_exempt_salary','opening_tax_liability','opening_tax_withheld')
    def _check_opening_amounts(self):
        for record in self:
            vals = (record.opening_paid_salary, record.opening_exempt_salary,
                    record.opening_tax_liability, record.opening_tax_withheld)
            if any(v < 0 for v in vals):
                raise ValidationError(_('Opening balances cannot be negative.'))
            if record.opening_exempt_salary > record.opening_paid_salary:
                raise ValidationError(_('Opening exempt salary cannot exceed opening paid salary.'))


class DvzEmployeeOpeningFields(models.Model):
    _inherit = 'hr.employee'

    dvz_fbr_opening_ids = fields.One2many(
        'dvz.employee.fbr.opening', 'employee_id', string='Opening FBR Balances',
        groups='hr.group_hr_manager,base.group_system,dvz_payroll_components.group_dvz_payroll_tax_manager')


class DvzPayslipOpeningLookup(models.Model):
    _inherit = 'hr.payslip'

    def _dvz_load_opening_from_employee(self):
        """Copy matching annual opening balances into DRAFT payslip tax fields.

        No existing payroll/accounting entry is changed. On recalculation, the
        source is employee opening balances, so no recurring manual entry is needed.
        """
        for slip in self:
            if slip.state != 'draft' or not slip.employee_id or not slip.date_to:
                continue
            tax_year = self.env['dvz.fbr.tax.year'].search([
                ('date_from', '<=', slip.date_to),
                ('date_to', '>=', slip.date_to),
                ('state', '=', 'approved')], limit=1)
            record = self.env['dvz.employee.fbr.opening'].search([
                ('employee_id', '=', slip.employee_id.id),
                ('tax_year_id', '=', tax_year.id),
                ('active', '=', True)], limit=1) if tax_year else False
            values = {
                'dvz_opening_paid_salary': record.opening_paid_salary if record else 0.0,
                'dvz_opening_exempt_salary': record.opening_exempt_salary if record else 0.0,
                'dvz_opening_tax_liability': record.opening_tax_liability if record else 0.0,
                'dvz_opening_tax_withheld': record.opening_tax_withheld if record else 0.0,
            }
            for key, value in values.items():
                setattr(slip, key, value)

    @api.onchange('employee_id', 'date_from', 'date_to')
    def _dvz_onchange_opening_fields(self):
        self._dvz_load_opening_from_employee()

    def action_dvz_calculate(self):
        # Refresh opening balances before the existing tax engine uses them.
        # Do not call write() on unrelated models or alter completed payslips.
        self._dvz_load_opening_from_employee()
        return super().action_dvz_calculate()
