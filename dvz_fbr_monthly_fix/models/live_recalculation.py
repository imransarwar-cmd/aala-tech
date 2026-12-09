"""Reactive read-only FBR estimates for the existing employee/payslip views.

The native salary rule is never executed from an onchange: salary-line writes
must happen through Odoo's normal Compute Sheet action after data is saved.
"""
from decimal import Decimal

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_round

from odoo.addons.dvz_payroll_components.models.payroll import dvz_employee_version_wage
from odoo.addons.dvz_payroll_components.models.tax_math import progressive_tax


class DvzFbrLiveEmployee(models.Model):
    _inherit = 'hr.employee'

    @api.onchange(
        'dvz_pf_enabled', 'dvz_pf_percent', 'dvz_pf_after_probation',
        'dvz_probation_status', 'dvz_medical_divisor_enabled',
        'dvz_medical_divisor', 'country_id',
    )
    def _onchange_dvz_live_fbr_preview(self):
        """Re-evaluate the original, nonstored FBR fields in the open form."""
        self._compute_dvz_fbr_annual_preview()


class DvzFbrLiveVersion(models.Model):
    _inherit = 'hr.version'

    def write(self, vals):
        result = super().write(vals)
        if 'wage' in vals or 'contract_wage' in vals:
            employees = self.mapped('employee_id')
            preview_fields = [
                'dvz_fbr_monthly_gross_preview',
                'dvz_fbr_monthly_pf_preview',
                'dvz_fbr_monthly_taxable_preview',
                'dvz_fbr_monthly_tax_preview',
                'dvz_fbr_annual_gross_preview',
                'dvz_fbr_annual_taxable_preview',
                'dvz_fbr_annual_tax_preview',
            ]
            if employees:
                employees.invalidate_recordset([f for f in preview_fields if f in employees._fields])
        return result

    @api.onchange('wage')
    def _onchange_dvz_wage_recalculate_preview(self):
        """Invalidate employee preview cache after editing native Wage."""
        employees = self.mapped('employee_id')
        if employees:
            employees.invalidate_recordset([
                field for field in (
                    'dvz_fbr_monthly_gross_preview',
                    'dvz_fbr_monthly_pf_preview',
                    'dvz_fbr_monthly_taxable_preview',
                    'dvz_fbr_monthly_tax_preview',
                    'dvz_fbr_annual_gross_preview',
                    'dvz_fbr_annual_taxable_preview',
                    'dvz_fbr_annual_tax_preview',
                ) if field in employees._fields
            ])


class DvzFbrLivePayslip(models.Model):
    _inherit = 'hr.payslip'

    at_fbr_live_monthly_preview = fields.Float(
        string='Live Monthly FBR Tax Estimate (PKR)',
        compute='_compute_at_fbr_live_monthly_preview', readonly=True,
        help='Instant estimate using current Wage, PF and Medical Divisor. '
             'The actual deduction is calculated by Compute Sheet using worked '
             'days, salary history and prior withholding.',
    )

    @api.depends(
        'employee_id', 'date_to', 'version_id',
        'employee_id.dvz_pf_enabled', 'employee_id.dvz_pf_percent',
        'employee_id.dvz_pf_after_probation', 'employee_id.dvz_probation_status',
        'employee_id.dvz_medical_divisor_enabled', 'employee_id.dvz_medical_divisor',
    )
    def _compute_at_fbr_live_monthly_preview(self):
        for slip in self:
            slip.at_fbr_live_monthly_preview = 0.0
            employee = slip.employee_id
            if not employee:
                continue
            payroll_date = slip.date_to or fields.Date.context_today(slip)
            year = self.env['dvz.fbr.tax.year'].search([
                ('state', '=', 'approved'),
                ('date_from', '<=', payroll_date),
                ('date_to', '>=', payroll_date),
            ], limit=1)
            if not year or not year.slab_ids:
                continue
            try:
                version = slip.version_id if 'version_id' in slip._fields else False
                wage = max(0.0, dvz_employee_version_wage(employee, payroll_date, version=version))
                eligible = (employee.dvz_pf_enabled and (
                    not employee.dvz_pf_after_probation
                    or employee.dvz_probation_status == 'confirmed'
                ))
                pf = wage * employee.dvz_pf_percent / 100.0 if eligible else 0.0
                taxable = max(0.0, wage - pf)
                if employee.dvz_medical_divisor_enabled:
                    taxable /= employee.dvz_medical_divisor or 1.10
                annual_tax = progressive_tax(Decimal(str(taxable * 12)), year._get_brackets())
                slip.at_fbr_live_monthly_preview = float_round(float(annual_tax) / 12, precision_digits=2)
            except (UserError, ValueError, ZeroDivisionError):
                # The existing module validates invalid configuration on save;
                # a temporary incomplete edit should not crash the payslip UI.
                continue

    @api.onchange('employee_id', 'version_id', 'date_from', 'date_to')
    def _onchange_at_fbr_live_tax(self):
        self._compute_at_fbr_live_monthly_preview()
