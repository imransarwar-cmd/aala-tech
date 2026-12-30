from dateutil.relativedelta import relativedelta
from datetime import date
from decimal import Decimal

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

from .tax_math import money, progressive_tax, monthly_withholding, medical_divisor_tax_base, fbr_withholding_override


def dvz_employee_version_wage(employee, payroll_date=None, version=None):
    """Use the official employee Employment Version/Contract wage.

    The version passed by the payslip always takes precedence over the
    current employee version, since historical payroll uses historical wages.
    This method never reads the obsolete custom employee salary field.
    """
    record = version
    if not record and payroll_date and hasattr(employee, '_get_version'):
        record = employee._get_version(payroll_date)
    if not record and 'version_id' in employee._fields:
        record = employee.version_id
    if not record and 'current_version_id' in employee._fields:
        record = employee.current_version_id
    for candidate in (record, employee):
        if not candidate:
            continue
        for field in ('wage', 'contract_wage'):
            if field in candidate._fields:
                value = candidate[field]
                if value is not False and value is not None:
                    return float(value)
    raise UserError(_('No Wage field is available on the employee Employment Version/Contract. Check the existing Payroll tab.'))


class DvzPayrollComponent(models.Model):
    _name = 'dvz.payroll.component'
    _description = 'Payroll Allowance / Deduction Type'
    _order = 'sequence, name'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    code = fields.Char(required=True, index=True)
    active = fields.Boolean(default=True)
    kind = fields.Selection([('allowance', 'Allowance'), ('deduction', 'Deduction')], required=True, default='allowance')
    tax_effect = fields.Selection([
        ('taxable', 'Taxable Earning'),
        ('exempt', 'Exempt Earning (Approved Only)'),
        ('pretax', 'Eligible Pre-tax Deduction (Approved Only)'),
        ('posttax', 'Post-tax Deduction'),
    ], required=True, default='taxable')
    calculation = fields.Selection([('fixed', 'Fixed Amount'), ('percent_basic', '% of Full Basic Salary'), ('percent_prorated_basic', '% of Prorated Basic Salary'), ('percent_full_basic', '% of Full Basic Salary (Legacy Alias)'), ('percent_gross', '% of Gross Salary')], default='fixed', required=True)
    default_amount = fields.Float(string='Default Amount / Rate', digits=(16, 2))
    proration = fields.Boolean(string='Prorate with Payable Days', default=False, help='OFF by default. Basic salary alone is automatically prorated. When enabled, this component is prorated once by payable/period days.')
    default_recurrence = fields.Selection([('monthly', 'Every Payroll'), ('once', 'Only Once')], default='monthly', required=True, string='Default Frequency')
    description = fields.Text()

    def _dvz_calculate_amount(self, configured_amount, full_basic, prorated_basic, gross_base, payable_days, period_days):
        """Fixed/percentage component calculation; never prorate by default.

        Gross-based percentages use gross BEFORE the current component and
        are evaluated after non-gross-based earnings to avoid cycles.
        """
        self.ensure_one()
        rate = money(configured_amount)
        if self.calculation == 'percent_prorated_basic':
            amount = money(money(prorated_basic) * rate / 100)
        elif self.calculation in ('percent_basic', 'percent_full_basic'):
            amount = money(money(full_basic) * rate / 100)
        elif self.calculation == 'percent_gross':
            amount = money(money(gross_base) * rate / 100)
        else:
            amount = rate
        if self.proration:
            if period_days <= 0:
                raise ValidationError(_('Payroll period days must be positive.'))
            # A % of prorated basic already reflects payable days: do not prorate again.
            if self.calculation != 'percent_prorated_basic':
                amount = money(amount * Decimal(str(payable_days)) / Decimal(str(period_days)))
        return money(amount)

    @api.constrains('code', 'kind', 'tax_effect', 'default_amount')
    def _check_component(self):
        for rec in self:
            if rec.default_amount < 0:
                raise ValidationError(_('Component amounts must be non-negative.'))
            if rec.calculation != 'fixed' and rec.default_amount > 100:
                raise ValidationError(_('Default percentage cannot exceed 100%.'))
            if rec.kind == 'allowance' and rec.tax_effect not in ('taxable', 'exempt'):
                raise ValidationError(_('An allowance must be taxable or exempt.'))
            if rec.kind == 'deduction' and rec.tax_effect not in ('pretax', 'posttax'):
                raise ValidationError(_('A deduction must be pre-tax or post-tax.'))
            if self.search_count([('code', '=', rec.code), ('id', '!=', rec.id)]):
                raise ValidationError(_('Component code must be unique.'))


class DvzEmployeeComponent(models.Model):
    _name = 'dvz.employee.component'
    _description = 'Employee Payroll Component Assignment'
    _order = 'employee_id, component_id'

    active = fields.Boolean(default=True)
    employee_id = fields.Many2one('hr.employee', required=True, ondelete='cascade', index=True)
    component_id = fields.Many2one('dvz.payroll.component', required=True, ondelete='restrict')
    calculation = fields.Selection(related='component_id.calculation', string='Calculation Method')
    tax_effect = fields.Selection(related='component_id.tax_effect', string='Tax Treatment')
    proration = fields.Boolean(related='component_id.proration', string='Prorate This Benefit')
    amount = fields.Float(string='Amount / Rate', digits=(16, 2), required=True)
    date_from = fields.Date(required=True, default=fields.Date.today)
    date_to = fields.Date()
    recurrence = fields.Selection([('monthly', 'Every Payroll'), ('once', 'Once')], default='monthly', required=True)
    note = fields.Char()

    @api.onchange('component_id')
    def _onchange_component_id(self):
        for rec in self:
            if rec.component_id:
                rec.amount = rec.component_id.default_amount
                rec.recurrence = rec.component_id.default_recurrence

    @api.constrains('amount', 'date_from', 'date_to')
    def _validate_assignment(self):
        for rec in self:
            if rec.amount < 0:
                raise ValidationError(_('Amount / Rate must not be negative.'))
            if rec.component_id.calculation != 'fixed' and rec.amount > 100:
                raise ValidationError(_('Employee benefit percentage cannot exceed 100%.'))
            if rec.date_to and rec.date_to < rec.date_from:
                raise ValidationError(_('End date precedes start date.'))


class DvzTaxYear(models.Model):
    _name = 'dvz.fbr.tax.year'
    _description = 'Pakistan FBR Salary Tax Year'
    _order = 'date_from desc'

    name = fields.Char(required=True, help='Example: Pakistan Tax Year 2027')
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    state = fields.Selection([('draft', 'Draft'), ('approved', 'Approved'), ('superseded', 'Superseded')], default='draft', required=True)
    source_url = fields.Char(string='Official FBR Source URL')
    source_document = fields.Binary(attachment=True, string='FBR Rate Card Attachment')
    source_filename = fields.Char()
    approved_by = fields.Many2one('res.users', readonly=True)
    approved_on = fields.Datetime(readonly=True)
    slab_ids = fields.One2many('dvz.fbr.tax.slab', 'year_id', string='Tax Slabs', copy=True)
    note = fields.Text()

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise ValidationError(_('Tax year end cannot precede its start.'))

    def _get_brackets(self):
        self.ensure_one()
        slabs = self.slab_ids.sorted('lower')
        return [(s.lower, s.upper if not s.open_ended else None, s.fixed_tax, s.rate) for s in slabs]

    def action_approve(self):
        if not (self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager') or self.env.user.has_group('hr.group_hr_manager')):
            raise UserError(_('Only a tax manager can approve FBR slabs.'))
        for rec in self:
            if not rec.source_url and not rec.source_document:
                raise UserError(_('Attach the official FBR source or enter the source URL.'))
            if not rec.slab_ids:
                raise UserError(_('Enter and verify all salary tax brackets.'))
            try:
                progressive_tax(Decimal('999999999999'), rec._get_brackets())
            except ValueError as exc:
                raise UserError(str(exc)) from exc
            existing = self.search([('id', '!=', rec.id), ('state', '=', 'approved'),
                                    ('date_from', '<=', rec.date_to), ('date_to', '>=', rec.date_from)])
            if existing:
                raise UserError(_('An approved tax year overlaps these dates.'))
            rec.write({'state': 'approved', 'approved_by': self.env.user.id,
                       'approved_on': fields.Datetime.now()})

    def action_draft(self):
        if not (self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager') or self.env.user.has_group('hr.group_hr_manager')):
            raise UserError(_('Only a tax manager may unlock tax rules.'))
        for rec in self:
            if self.env['dvz.payroll.run'].search_count([('tax_year_id', '=', rec.id), ('state', '=', 'approved')]):
                raise UserError(_('This tax year is already used in approved payroll calculations. Create a new version.'))
            rec.write({'state': 'draft', 'approved_by': False, 'approved_on': False})

    def write(self, vals):
        protected = {'date_from', 'date_to', 'slab_ids', 'source_url', 'source_document'}
        if protected.intersection(vals):
            if any(rec.state != 'draft' for rec in self):
                raise UserError(_('Approved tax rules are locked. Create a new draft year or unlock it through approval workflow.'))
        return super().write(vals)


class DvzTaxSlab(models.Model):
    _name = 'dvz.fbr.tax.slab'
    _description = 'FBR Annual Salary Tax Bracket'
    _order = 'lower, id'

    year_id = fields.Many2one('dvz.fbr.tax.year', required=True, ondelete='cascade')
    lower = fields.Float(string='Annual Income From (PKR)', required=True, digits=(16, 2))
    upper = fields.Float(string='Annual Income To (PKR)', digits=(16, 2))
    open_ended = fields.Boolean(string='Final Open-ended Slab')
    fixed_tax = fields.Float(string='Fixed Tax (PKR)', digits=(16, 2))
    rate = fields.Float(string='Tax on Excess (%)', digits=(8, 4))

    @api.constrains('lower', 'upper', 'rate', 'fixed_tax', 'open_ended')
    def _check_slabs(self):
        for rec in self:
            if rec.lower < 0 or rec.fixed_tax < 0 or not 0 <= rec.rate <= 100:
                raise ValidationError(_('Tax bracket amounts or rates are invalid.'))
            if not rec.open_ended and rec.upper <= rec.lower:
                raise ValidationError(_('The upper bracket must exceed the lower bracket.'))

    def write(self, vals):
        if any(rec.year_id.state != 'draft' for rec in self):
            raise UserError(_('Approved tax slabs cannot be edited.'))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        if any(self.env['dvz.fbr.tax.year'].browse(vals['year_id']).state != 'draft'
               for vals in vals_list if vals.get('year_id')):
            raise UserError(_('Add brackets only to a draft tax year.'))
        return super().create(vals_list)

    def unlink(self):
        if any(rec.year_id.state != 'draft' for rec in self):
            raise UserError(_('Approved tax slabs cannot be deleted.'))
        return super().unlink()


class DvzPayrollEmployee(models.Model):
    _inherit = 'hr.employee'

    # UI-only nationality code for the FBR Tax tab.
    dvz_nationality_code = fields.Char(
        related='country_id.code', readonly=True,
        groups='hr.group_hr_manager,base.group_system,dvz_payroll_components.group_dvz_payroll_tax_manager',
    )

    def action_dvz_confirm_probation_prompt(self):
        self.ensure_one()
        if self.dvz_probation_status not in ('probation', 'extended'):
            raise UserError(_('Only employees on probation can request confirmation.'))
        if not self.contract_date_start:
            raise UserError(_('Set Joining Date in Contract Details first.'))
        from .payroll import dvz_employee_version_wage
        current = dvz_employee_version_wage(self, fields.Date.today())
        if current <= 0:
            raise UserError(_('Set the native Odoo Wage in Contract Details first.'))
        return {
            'type': 'ir.actions.act_window', 'name': _('Confirm Probation / Salary Review'),
            'res_model': 'dvz.probation.confirm', 'view_mode': 'form', 'target': 'new',
            'context': {'default_employee_id': self.id, 'default_proposed_wage': current,
                        'default_effective_date': max(fields.Date.today(),
                                self.dvz_probation_end + relativedelta(days=1) if self.dvz_probation_end else fields.Date.today())},
        }

    dvz_component_ids = fields.One2many('dvz.employee.component', 'employee_id', string='Payroll Components', groups='hr.group_hr_user')
    dvz_salary_review_ids = fields.One2many('dvz.employee.salary.review', 'employee_id', string='Salary Reviews')
    dvz_payroll_currency_id = fields.Many2one('res.currency', string='Expected Payroll Currency', compute='_compute_dvz_payroll_currency')
    dvz_payroll_currency_warning = fields.Char(string='Payroll Currency Warning', compute='_compute_dvz_payroll_currency')

    @api.depends('country_id', 'company_id', 'company_id.country_id', 'company_id.currency_id')
    def _compute_dvz_payroll_currency(self):
        """Nationality-based desired denomination (not an FX conversion).

        IMPORTANT: the native Odoo Wage monetary widget and actual payroll
        accounting still follow the installed payroll localization/company
        currency. Never pass a relabeled nominal amount to accounting.
        """
        currency_model = self.env['res.currency']
        for employee in self:
            company = employee.company_id or self.env.company
            nationality = employee.country_id.code if employee.country_id else False
            expected_code = {'PK': 'PKR', 'SA': 'SAR'}.get(nationality)
            expected = (currency_model.search([('name', '=', expected_code)], limit=1)
                        if expected_code else company.currency_id)
            employee.dvz_payroll_currency_id = expected or company.currency_id
            if expected_code and not expected:
                employee.dvz_payroll_currency_warning = _(
                    'Currency %s is not installed. Enable it in Accounting currencies before using payroll.') % expected_code
            elif expected_code and company.currency_id != expected:
                employee.dvz_payroll_currency_warning = _(
                    'Payroll currency %s differs from company currency %s. Verify the payroll setup before payment.') % (expected_code, company.currency_id.name)
            else:
                employee.dvz_payroll_currency_warning = False

    # Historical field retained to avoid dropping existing values on upgrade.
    # No longer shown or read for payroll: native contract_date_start is the source of truth.
    dvz_joining_date = fields.Date(string='Legacy Joining Date', readonly=True)
    dvz_probation_months = fields.Integer(string='Probation Months', default=3)

    @api.onchange('contract_date_start', 'dvz_probation_months')
    def _onchange_dvz_joining_probation(self):
        for employee in self:
            if employee.contract_date_start:
                employee.dvz_probation_start = employee.contract_date_start
                employee.dvz_probation_end = employee.contract_date_start + relativedelta(months=employee.dvz_probation_months or 3, days=-1)
                if employee.dvz_probation_status in ('not_started', False):
                    employee.dvz_probation_status = 'probation'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._dvz_prepare_joining_values(vals)
        return super().create(vals_list)

    def write(self, vals):
        if 'contract_date_start' in vals or 'dvz_probation_months' in vals:
            for employee in self:
                updated = dict(vals)
                self._dvz_prepare_joining_values(updated, employee)
                super(DvzPayrollEmployee, employee).write(updated)
            return True
        return super().write(vals)

    @api.model
    def _dvz_prepare_joining_values(self, vals, employee=None):
        date = vals.get('contract_date_start') or (employee.contract_date_start if employee else False)
        if not date:
            return
        date = fields.Date.to_date(date)
        months = vals.get('dvz_probation_months') or (employee.dvz_probation_months if employee else 3) or 3
        if months < 1 or months > 24:
            raise ValidationError(_('Probation duration must be between 1 and 24 months.'))
        if 'dvz_probation_start' not in vals:
            vals['dvz_probation_start'] = date
        if 'dvz_probation_end' not in vals:
            vals['dvz_probation_end'] = date + relativedelta(months=months, days=-1)
        if not employee or employee.dvz_probation_status == 'not_started':
            vals.setdefault('dvz_probation_status', 'probation')

    @api.constrains('dvz_probation_months')
    def _check_dvz_probation_months(self):
        for employee in self:
            if employee.dvz_probation_months < 1 or employee.dvz_probation_months > 24:
                raise ValidationError(_('Probation duration must be between 1 and 24 months.'))

    dvz_probation_start = fields.Date(string='Probation Start')
    dvz_probation_end = fields.Date(string='Probation End')
    dvz_probation_status = fields.Selection([
        ('not_started', 'Not Started'), ('probation', 'On Probation'),
        ('extended', 'Extended'), ('confirmed', 'Confirmed')],
        string='Probation Status', default='not_started')
    dvz_probation_salary = fields.Float(string='Probation Monthly Salary', digits=(16, 2))
    dvz_confirmed_salary = fields.Float(string='Confirmed Monthly Salary', digits=(16, 2),
        help='Reference only: change the official Employment Version/Contract wage to apply any increment.')
    dvz_pf_percent = fields.Float(string='Employee PF Percentage', digits=(16, 2), default=5.0)
    dvz_pf_enabled = fields.Boolean(string='PF Eligible', default=False)
    dvz_pf_after_probation = fields.Boolean(string='PF After Probation', default=True)
    dvz_medical_divisor_enabled = fields.Boolean(
        string='Use Medical Divisor for Tax Preview', default=False,
        help='Optional payroll-sheet method only: (Taxable before adjustment - applied PF) / medical divisor. NOT an automatic FBR medical exemption.')
    dvz_medical_divisor = fields.Float(
        string='Medical Divisor', default=1.10, digits=(16, 4),
        help='Default 1.10. Enable the separate checkbox to use this spreadsheet calculation.')

    dvz_fbr_tax_method = fields.Selection([
        ('automatic', 'Automatic (FBR Slabs)'),
        ('fixed', 'Fixed Monthly Tax'),
    ], string='FBR Tax Method', required=True, default='automatic',
        groups='hr.group_hr_manager,base.group_system,dvz_payroll_components.group_dvz_payroll_tax_manager',
        help='Automatic uses the approved FBR slabs. Fixed replaces the calculated monthly withholding with the amount below.')
    dvz_fbr_fixed_monthly_tax = fields.Float(
        string='Fixed Monthly Tax (PKR)', digits=(16, 2), default=0.0,
        groups='hr.group_hr_manager,base.group_system,dvz_payroll_components.group_dvz_payroll_tax_manager',
        help='Authorized monthly withholding override, not an extra deduction. It is not prorated for unpaid leave; review statutory liability and reconciliation separately.')

    @api.constrains('dvz_fbr_tax_method', 'dvz_fbr_fixed_monthly_tax')
    def _dvz_check_fixed_fbr_tax(self):
        for employee in self.sudo():
            amount = Decimal(str(employee.dvz_fbr_fixed_monthly_tax or 0))
            if not amount.is_finite() or amount < 0:
                raise ValidationError(_('Fixed monthly FBR tax must be a finite, non-negative amount.'))
            if employee.dvz_fbr_tax_method == 'fixed':
                try:
                    fbr_withholding_override(0, amount)
                except ValueError as exc:
                    raise ValidationError(_(str(exc))) from exc

    def _dvz_fixed_fbr_amount(self, for_preview=False):
        """Read the manager-only tax setting; allow unfinished form previews.

        Employee onchange runs before the user can enter the fixed amount.
        Saving the record and calculating payroll still require a positive
        amount; only the read-only form estimate may temporarily show zero.
        """
        self.ensure_one()
        # Payroll officers may compute a payslip without access to edit tax settings.
        employee = self.sudo()
        if employee.country_id.code == 'PK' and employee.dvz_fbr_tax_method == 'fixed':
            try:
                return fbr_withholding_override(0, employee.dvz_fbr_fixed_monthly_tax)
            except ValueError as exc:
                if for_preview:
                    return Decimal('0.00')
                raise UserError(_(str(exc))) from exc
        return None

    dvz_fbr_monthly_gross_preview = fields.Float(
        string='Monthly Gross Salary (PKR)', compute='_compute_dvz_fbr_annual_preview', readonly=True)
    dvz_fbr_monthly_pf_preview = fields.Float(
        string='Monthly PF for Tax Preview (PKR)', compute='_compute_dvz_fbr_annual_preview', readonly=True)
    dvz_fbr_monthly_taxable_preview = fields.Float(
        string='Monthly Adjusted Taxable Salary (PKR)', compute='_compute_dvz_fbr_annual_preview', readonly=True)
    dvz_fbr_monthly_tax_preview = fields.Float(
        string='Estimated Monthly FBR Tax (PKR)', compute='_compute_dvz_fbr_annual_preview', readonly=True,
        help='Automatic: annual estimate divided by 12. Fixed: configured monthly withholding. Actual automatic payslips use approved slabs, previous withholding and remaining payroll periods.')

    dvz_fbr_annual_gross_preview = fields.Float(
        string='Annual Salary (12-Month Estimate, PKR)',
        compute='_compute_dvz_fbr_annual_preview', readonly=True,
        help='Current native monthly wage multiplied by 12. This is a snapshot estimate, not historical annual earnings.')
    dvz_fbr_annual_taxable_preview = fields.Float(
        string='Annual Taxable Salary (Spreadsheet Preview, PKR)',
        compute='_compute_dvz_fbr_annual_preview', readonly=True,
        help='Optional preview based on native wage, 5% PF when enabled, and medical divisor when enabled. Not a confirmed FBR taxable figure.')

    dvz_fbr_annual_tax_preview = fields.Float(
        string='Estimated Annual FBR Tax (PKR)',
        compute='_compute_dvz_fbr_annual_preview', readonly=True,
        help='Illustrative annual tax on the adjusted taxable preview using approved FBR tax-year slabs; 0 if no approved slabs apply. Actual payslip withholding is calculated separately.')

    @api.depends('dvz_pf_enabled', 'dvz_pf_percent', 'dvz_medical_divisor_enabled', 'dvz_medical_divisor',
                 'country_id', 'dvz_fbr_tax_method', 'dvz_fbr_fixed_monthly_tax')
    def _compute_dvz_fbr_annual_preview(self):
        for employee in self:
            try:
                wage = max(0.0, dvz_employee_version_wage(employee, fields.Date.context_today(employee)))
            except UserError:
                wage = 0.0
            # A 12-month illustration; the existing payroll calculation still
            # handles effective dates, benefits, payable days and tax slabs.
            pf = wage * employee.dvz_pf_percent / 100.0 if employee.dvz_pf_enabled else 0.0
            taxable = max(0.0, wage - pf)
            if employee.dvz_medical_divisor_enabled:
                taxable = taxable / (employee.dvz_medical_divisor or 1.10)
            employee.dvz_fbr_monthly_gross_preview = round(wage, 2)
            employee.dvz_fbr_monthly_pf_preview = round(pf, 2)
            employee.dvz_fbr_monthly_taxable_preview = round(taxable, 2)
            employee.dvz_fbr_annual_gross_preview = round(wage * 12, 2)
            employee.dvz_fbr_annual_taxable_preview = round(taxable * 12, 2)
            annual_tax = 0.0
            today = fields.Date.context_today(employee)
            tax_year = self.env['dvz.fbr.tax.year'].search([
                ('state', '=', 'approved'), ('date_from', '<=', today),
                ('date_to', '>=', today)], limit=1)
            if tax_year and tax_year.slab_ids:
                try:
                    annual_tax = float(progressive_tax(taxable * 12, tax_year._get_brackets()))
                except ValueError:
                    annual_tax = 0.0
            employee.dvz_fbr_annual_tax_preview = round(annual_tax, 2)
            fixed_amount = employee._dvz_fixed_fbr_amount(for_preview=True)
            employee.dvz_fbr_monthly_tax_preview = (
                float(fixed_amount) if fixed_amount is not None else round(annual_tax / 12.0, 2))



    @api.constrains('dvz_probation_start', 'dvz_probation_end', 'dvz_pf_percent', 'dvz_medical_divisor')
    def _dvz_check_employee_payroll(self):
        for employee in self:
            if employee.dvz_probation_start and employee.dvz_probation_end and employee.dvz_probation_end < employee.dvz_probation_start:
                raise ValidationError(_('Probation end cannot precede the start date.'))
            if not 0 <= employee.dvz_pf_percent <= 100:
                raise ValidationError(_('PF percentage must be between 0 and 100.'))
            if not 1.0 <= employee.dvz_medical_divisor <= 10.0:
                raise ValidationError(_('Medical divisor must be between 1.00 and 10.00.'))



class DvzPayrollRun(models.Model):
    _name = 'dvz.payroll.run'
    _description = 'Payroll Components and FBR Tax Calculation Preview'
    _order = 'date_to desc, id desc'

    name = fields.Char(default='New', copy=False, readonly=True)
    state = fields.Selection([('draft', 'Draft'), ('calculated', 'Calculated'), ('approved', 'Approved')], default='draft', required=True)
    employee_id = fields.Many2one('hr.employee', required=True, index=True)
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    payment_date = fields.Date(required=True, default=fields.Date.today, help='Determines which FBR tax year applies; confirm local statutory treatment.')
    tax_year_id = fields.Many2one('dvz.fbr.tax.year', string='Approved Tax Year', readonly=True)
    base_salary = fields.Float(string='Monthly Basic Salary (PKR)', digits=(16, 2))
    payable_days = fields.Float(default=30)
    period_days = fields.Float(default=30)
    ytd_taxable_prior = fields.Float(string='Additional Prior Taxable Income Since Opening (PKR)', digits=(16, 2), help='Actual eligible taxable salary paid since July 1, excluding this run.')
    ytd_tax_paid_prior = fields.Float(string='Additional Tax Withheld Since Opening (PKR)', digits=(16, 2), help='Withheld year-to-date from all relevant employers / adjustments, as applicable.')
    opening_paid_salary = fields.Float(string='Opening Paid Salary (PKR)', digits=(16, 2),
        help='Actual salary already paid in the current FBR tax year before migration; enter once per calculation baseline.')
    opening_exempt_salary = fields.Float(string='Opening Exempt Salary (PKR)', digits=(16, 2),
        help='Legally confirmed exempt part of opening paid salary. The remainder is included in the opening taxable base.')
    opening_tax_liability = fields.Float(string='Opening Tax Liability (PKR)', digits=(16, 2),
        help='Previously calculated liability for audit only; not deducted again from the employee salary.')
    opening_tax_withheld = fields.Float(string='Opening Tax Withheld (PKR)', digits=(16, 2),
        help='Tax already withheld from salary before migration; deducted from annual withholding liability.')
    manual_appraisal = fields.Float(string='Appraisal / (Freeze) (PKR)', digits=(16, 2),
        help='Signed adjustment to basic salary; a negative value reduces taxable salary.')
    manual_pf = fields.Float(string='Employee Contribution PF (PKR)', digits=(16, 2))
    manual_arrears = fields.Float(string='Arrears (PKR)', digits=(16, 2))
    manual_leave_encashment = fields.Float(string='Leave Encashment (PKR)', digits=(16, 2))
    manual_fuel = fields.Float(string='Fuel (PKR)', digits=(16, 2))
    manual_cash = fields.Float(string='Cash (PKR)', digits=(16, 2))
    manual_advance = fields.Float(string='Advance Adjustment (PKR)', digits=(16, 2))
    manual_incentive = fields.Float(string='Incentive (PKR)', digits=(16, 2))
    bank_transfer_salary = fields.Float(string='Bank Transfer Salary (PKR)', digits=(16, 2),
        help='Informational bank split from salary sheet; not additional earnings and not taxed twice.')
    conversion_rate = fields.Float(string='PKR per SAR (Conversion Rate)', digits=(16, 6),
        help='For informational conversion only. Tax is calculated in PKR.')
    payable_sar = fields.Float(string='Payable SAR (Preview)', digits=(16, 2), readonly=True)
    manual_line_ids = fields.One2many('dvz.payroll.manual.line', 'run_id',
        string='Other Manual Allowances and Deductions', copy=True)
    opening_taxable_amount = fields.Float(string='Opening Taxable Salary (PKR)', digits=(16, 2), readonly=True)
    projected_monthly_taxable = fields.Float(string='Projected Taxable Monthly (PKR)', digits=(16, 2), help='0 uses this run taxable amount as projection.')
    remaining_periods = fields.Integer(string='Periods Left Including Current', default=1, required=True)
    manual_tax_adjustment = fields.Float(string='Approved Tax Adjustment (PKR)', digits=(16, 2))
    line_ids = fields.One2many('dvz.payroll.run.line', 'run_id', string='Component Breakdown', readonly=True)
    taxable_current = fields.Float(readonly=True)
    gross_current = fields.Float(readonly=True)
    deductions_current = fields.Float(readonly=True)
    annual_salary = fields.Float(string='Annualized Gross Salary (12 Months, PKR)', readonly=True)
    annualized_taxable_12 = fields.Float(string='Annualized Taxable Salary (12 Months, PKR)', readonly=True)
    medical_adjusted_current = fields.Float(string='Monthly Taxable After Medical Method (PKR)', readonly=True)
    projected_annual_taxable = fields.Float(string='Annual Taxable Salary (PKR)', readonly=True)
    annual_tax = fields.Float(readonly=True)
    tax_withheld = fields.Float(readonly=True)
    net_payable = fields.Float(readonly=True)
    approver_id = fields.Many2one('res.users', readonly=True)
    approved_on = fields.Datetime(readonly=True)
    notes = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                vals['name'] = 'PAY/%s' % fields.Datetime.now().strftime('%Y%m%d%H%M%S%f')
        return super().create(vals_list)

    @api.onchange('employee_id')
    def _onchange_employee(self):
        if self.employee_id:
            self.base_salary = dvz_employee_version_wage(self.employee_id, self.date_to or fields.Date.today())

    @api.constrains('date_from', 'date_to', 'period_days', 'payable_days', 'remaining_periods', 'ytd_taxable_prior', 'ytd_tax_paid_prior', 'opening_paid_salary', 'opening_exempt_salary', 'opening_tax_liability', 'opening_tax_withheld')
    def _validate_inputs(self):
        for rec in self:
            if rec.date_from > rec.date_to or rec.period_days <= 0 or rec.payable_days < 0 or rec.payable_days > rec.period_days:
                raise ValidationError(_('Invalid payroll dates or payable days.'))
            if rec.remaining_periods <= 0 or any(v < 0 for v in (rec.ytd_taxable_prior, rec.ytd_tax_paid_prior, rec.opening_paid_salary, rec.opening_exempt_salary, rec.opening_tax_liability, rec.opening_tax_withheld)) or rec.opening_exempt_salary > rec.opening_paid_salary:
                raise ValidationError(_('Invalid tax year-to-date inputs.'))

    def action_calculate(self):
        for rec in self:
            if rec.state == 'approved':
                raise UserError(_('Approved payroll calculations cannot be recomputed.'))
            year = self.env['dvz.fbr.tax.year'].search([
                ('state', '=', 'approved'), ('date_from', '<=', rec.payment_date),
                ('date_to', '>=', rec.payment_date)], limit=1)
            if not year:
                raise UserError(_('No approved FBR tax year covers this payment date. Configure the official slabs first.'))
            basic = money(money(rec.base_salary) * Decimal(str(rec.payable_days)) / Decimal(str(rec.period_days)))
            current_taxable = basic
            gross = basic
            deductions = Decimal('0.00')
            pf_applied = Decimal('0.00')
            pf_for_divisor = Decimal('0.00')
            one_time_taxable = Decimal('0.00')
            vals = []

            def apply_component(comp, amount, assignment_id=False, one_time=False):
                nonlocal gross, deductions, current_taxable, one_time_taxable, pf_applied, pf_for_divisor
                amount = money(amount)
                if comp.kind == 'allowance':
                    gross += amount
                    if comp.tax_effect == 'taxable':
                        current_taxable += amount
                        if one_time:
                            one_time_taxable += amount
                else:
                    deductions += amount
                    if comp.code == 'PF_EMPLOYEE':
                        pf_applied += amount
                        if comp.tax_effect != 'pretax':
                            pf_for_divisor += amount
                    if comp.tax_effect == 'pretax':
                        current_taxable -= amount
                        if one_time:
                            one_time_taxable -= amount
                vals.append((0, 0, {'component_id': comp.id, 'assignment_id': assignment_id or False,
                                    'name': comp.name, 'kind': comp.kind, 'tax_effect': comp.tax_effect,
                                    'amount': float(amount)}))

            # Workbook column labels are explicit manual inputs. Their tax effect
            # comes from the component master, not from hardcoded exemption assumptions.
            named_inputs = {
                'APPRAISAL': rec.manual_appraisal,
                'PF_EMPLOYEE': rec.manual_pf,
                'ARREARS': rec.manual_arrears,
                'LEAVE_ENCASH': rec.manual_leave_encashment,
                'FUEL': rec.manual_fuel,
                'CASH': rec.manual_cash,
                'ADVANCE_ADJ': rec.manual_advance,
                'INCENTIVE': rec.manual_incentive,
            }
            master_components = self.env['dvz.payroll.component'].search([
                ('code', 'in', list(named_inputs)), ('active', '=', True)])
            by_code = {c.code: c for c in master_components}
            for code, amount in named_inputs.items():
                amount = money(amount)
                if not amount:
                    continue
                comp = by_code.get(code)
                if not comp:
                    raise UserError(_('Missing payroll component configuration for %s.') % code)
                if code != 'APPRAISAL' and amount < 0:
                    raise UserError(_('Enter positive values for %s; the component type controls the sign.') % comp.name)
                apply_component(comp, amount)

            assignments = self.env['dvz.employee.component'].search([
                ('employee_id', '=', rec.employee_id.id), ('active', '=', True),
                ('date_from', '<=', rec.date_to), '|', ('date_to', '=', False), ('date_to', '>=', rec.date_from)])
            # Evaluate gross-based percentages last, on gross already built by other allowances.
            assignments = assignments.sorted(key=lambda a: a.component_id.calculation == 'percent_gross')
            for assignment in assignments:
                if assignment.recurrence == 'once':
                    already = self.env['dvz.payroll.run.line'].search_count([
                        ('assignment_id', '=', assignment.id), ('run_id.state', '=', 'approved'),
                        ('run_id', '!=', rec.id)])
                    if already:
                        continue
                comp = assignment.component_id
                # A nonzero manual salary-sheet cell overrides the recurring
                # assignment of the same code for this one payroll run.
                if comp.code in named_inputs and money(named_inputs[comp.code]):
                    continue
                amount = comp._dvz_calculate_amount(assignment.amount, rec.base_salary, basic, gross, rec.payable_days, rec.period_days)
                apply_component(comp, amount, assignment.id, one_time=(assignment.recurrence == 'once'))

            for manual in rec.manual_line_ids:
                comp = manual.component_id
                if not comp.active:
                    raise UserError(_('Inactive component in manual input: %s') % comp.name)
                amount = money(manual.amount)
                if amount < 0:
                    raise UserError(_('Manual additional component amounts must be non-negative.'))
                amount = comp._dvz_calculate_amount(amount, rec.base_salary, basic, gross, rec.payable_days, rec.period_days)
                apply_component(comp, amount)

            # Calculate PF for the optional spreadsheet tax comparison only.
            # This must not insert a new cash PF deduction or alter old payslips.
            emp = rec.employee_id
            pf_eligible = emp.dvz_pf_enabled and (not emp.dvz_pf_after_probation or emp.dvz_probation_status == 'confirmed')
            if pf_eligible and not pf_applied and not money(rec.manual_pf):
                pf_for_divisor = money(basic * Decimal(str(emp.dvz_pf_percent)) / 100)
            current_taxable = max(Decimal('0.00'), money(current_taxable))
            medical_current = medical_divisor_tax_base(
                current_taxable, pf_for_divisor, emp.dvz_medical_divisor, emp.dvz_medical_divisor_enabled)
            recurring_medical = medical_divisor_tax_base(
                max(Decimal('0.00'), money(current_taxable - one_time_taxable)),
                pf_for_divisor, emp.dvz_medical_divisor, emp.dvz_medical_divisor_enabled)
            opening_taxable = money(rec.opening_paid_salary - rec.opening_exempt_salary)
            # Never annualize confirmed one-time employee benefits as recurring income.
            projected = (money(rec.projected_monthly_taxable) if rec.projected_monthly_taxable > 0
                         else recurring_medical)
            annual = money(opening_taxable + money(rec.ytd_taxable_prior)
                           + medical_current + projected * (rec.remaining_periods - 1))
            previously_withheld = money(rec.opening_tax_withheld) + money(rec.ytd_tax_paid_prior)
            try:
                annual_tax = progressive_tax(annual, year._get_brackets())
                withheld = monthly_withholding(annual_tax, previously_withheld, rec.remaining_periods)
            except ValueError as exc:
                raise UserError(str(exc)) from exc
            withheld = max(Decimal('0.00'), money(withheld + money(rec.manual_tax_adjustment)))
            net = money(gross - deductions - withheld)
            payable_sar = money(net / Decimal(str(rec.conversion_rate))) if rec.conversion_rate > 0 else Decimal('0.00')
            rec.write({'line_ids': [(5, 0, 0)] + vals,
                       'tax_year_id': year.id, 'taxable_current': float(current_taxable),
                       'gross_current': float(money(gross)),
                       'deductions_current': float(money(deductions)),
                       'opening_taxable_amount': float(opening_taxable),
                       'projected_annual_taxable': float(annual),
                       'medical_adjusted_current': float(medical_current),
                       'annual_salary': float(money(gross * 12)),
                       'annualized_taxable_12': float(money(medical_current * 12)),
                       'annual_tax': float(annual_tax),
                       'tax_withheld': float(withheld),
                       'net_payable': float(net), 'payable_sar': float(payable_sar),
                       'state': 'calculated'})

    def action_approve(self):
        if not (self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager') or self.env.user.has_group('hr.group_hr_manager')):
            raise UserError(_('Only Payroll Tax Managers may approve calculations.'))
        for rec in self:
            if rec.state != 'calculated':
                raise UserError(_('Calculate the payroll before approval.'))
            if self.search_count([('id', '!=', rec.id), ('employee_id', '=', rec.employee_id.id),
                                  ('state', '=', 'approved'), ('date_from', '<=', rec.date_to),
                                  ('date_to', '>=', rec.date_from)]):
                raise UserError(_('An approved payroll calculation already overlaps this employee and period.'))
            rec.write({'state': 'approved', 'approver_id': self.env.user.id,
                       'approved_on': fields.Datetime.now()})

    def write(self, vals):
        if any(rec.state == 'approved' for rec in self):
            if set(vals) - {'notes'}:
                raise UserError(_('Approved payroll calculation is locked.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.state == 'approved' for rec in self):
            raise UserError(_('Cannot delete an approved payroll calculation.'))
        return super().unlink()


class DvzPayrollRunLine(models.Model):
    _name = 'dvz.payroll.run.line'
    _description = 'Payroll Calculation Component Snapshot'
    _order = 'id'

    run_id = fields.Many2one('dvz.payroll.run', required=True, ondelete='cascade', index=True)
    assignment_id = fields.Many2one('dvz.employee.component', ondelete='set null')
    component_id = fields.Many2one('dvz.payroll.component', ondelete='restrict')
    name = fields.Char(required=True)
    kind = fields.Selection([('allowance', 'Allowance'), ('deduction', 'Deduction')])
    tax_effect = fields.Selection([('taxable', 'Taxable Earning'), ('exempt', 'Exempt'),
                                   ('pretax', 'Pre-tax Deduction'), ('posttax', 'Post-tax Deduction')])
    amount = fields.Float(digits=(16, 2), readonly=True)


class DvzPayrollManualLine(models.Model):
    _name = 'dvz.payroll.manual.line'
    _description = 'Additional Manual Payroll Allowance or Deduction'
    _order = 'id'

    run_id = fields.Many2one('dvz.payroll.run', required=True, ondelete='cascade', index=True)
    component_id = fields.Many2one('dvz.payroll.component', required=True, ondelete='restrict')
    amount = fields.Float(string='Amount / Rate (PKR)', required=True, digits=(16, 2))
    tax_effect = fields.Selection(related='component_id.tax_effect', readonly=True)
    note = fields.Char()

    @api.constrains('amount')
    def _check_amount(self):
        for rec in self:
            if rec.amount < 0:
                raise ValidationError(_('Manual allowance or deduction value cannot be negative.'))

    @api.model_create_multi
    def create(self, vals_list):
        if any(self.env['dvz.payroll.run'].browse(v['run_id']).state == 'approved'
               for v in vals_list if v.get('run_id')):
            raise UserError(_('Cannot change approved payroll inputs.'))
        return super().create(vals_list)

    def write(self, vals):
        if any(rec.run_id.state == 'approved' for rec in self):
            raise UserError(_('Cannot change approved payroll inputs.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.run_id.state == 'approved' for rec in self):
            raise UserError(_('Cannot change approved payroll inputs.'))
        return super().unlink()
