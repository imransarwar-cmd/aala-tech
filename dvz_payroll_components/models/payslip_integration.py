"""Extend existing om_hr_payroll payslips; no second payroll records are created.

Pay computations are previewed on the payslip. Salary rule installation is an
explicit manager action, never an automatic mutation of existing structures.
"""
from datetime import timedelta
from decimal import Decimal
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from .tax_math import (money, progressive_tax, monthly_withholding, medical_divisor_tax_base,
                       salary_after_unpaid_leave, fbr_withholding_override)
from .payroll import dvz_employee_version_wage


class DvzPayslipComponent(models.Model):
    _name = 'dvz.payslip.component'
    _description = 'Monthly Allowance / Deduction on Existing Payslip'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    assignment_id = fields.Many2one('dvz.employee.component', string='Employee Assignment', readonly=True, ondelete='set null', index=True)
    payslip_id = fields.Many2one('hr.payslip', required=True, ondelete='cascade', index=True)
    component_id = fields.Many2one('dvz.payroll.component', required=True, ondelete='restrict')
    name = fields.Char(related='component_id.name', readonly=True)
    code = fields.Char(related='component_id.code', readonly=True)
    kind = fields.Selection(related='component_id.kind', readonly=True)
    calculation = fields.Selection(related='component_id.calculation', string='Calculation Method', readonly=True)
    proration = fields.Boolean(related='component_id.proration', string='Prorate Benefit', readonly=True)
    recurrence = fields.Selection(related='assignment_id.recurrence', string='Frequency', readonly=True)
    tax_effect = fields.Selection(related='component_id.tax_effect', readonly=True)
    amount = fields.Float(string='Monthly Amount / Rate (PKR)', digits=(16,2), required=True)
    calculated_amount = fields.Float(string='Applied Amount (PKR)', digits=(16,2), readonly=True)
    note = fields.Char()

    @api.constrains('amount')
    def _check_amount(self):
        for line in self:
            if line.amount < 0:
                raise ValidationError(_('Monthly component cannot be negative. Use the correct component type.'))

    @api.constrains('payslip_id', 'component_id')
    def _no_duplicate(self):
        for line in self:
            if self.search_count([('payslip_id','=',line.payslip_id.id),('component_id','=',line.component_id.id),('id','!=',line.id)]):
                raise ValidationError(_('Add each component once per payslip; change its monthly amount instead.'))

    def _check_editable(self):
        for line in self:
            if line.payslip_id.state not in ('draft', 'verify'):
                raise UserError(_('Only draft payslip monthly inputs may be modified.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            slip = self.env['hr.payslip'].browse(vals.get('payslip_id'))
            if slip and slip.state != 'draft':
                raise UserError(_('Monthly input can only be added to a draft payslip.'))
        return super().create(vals_list)

    def write(self, vals):
        if {'amount','component_id','payslip_id'}.intersection(vals):
            self._check_editable()
        return super().write(vals)

    def unlink(self):
        self._check_editable()
        return super().unlink()


class DvzPayslipWorkday(models.Model):
    _name = 'dvz.payslip.workday'
    _description = 'Payroll Attendance and Leave Day Breakdown'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    payslip_id = fields.Many2one('hr.payslip', required=True, ondelete='cascade')
    kind = fields.Selection([
        ('present','Present / Attendance'),
        ('annual','Approved Annual Leave (Paid)'),
        ('rest','Rest Day (Unpaid)'),
        ('absent','Absent / Unpaid Leave'),
    ], required=True)
    days = fields.Float(required=True, digits=(12,2))
    payable = fields.Boolean(compute='_compute_payable', store=True)
    remarks = fields.Char()

    @api.depends('kind')
    def _compute_payable(self):
        for line in self:
            line.payable = line.kind in ('present','annual')

    @api.constrains('days')
    def _check_days(self):
        for line in self:
            if line.days < 0:
                raise ValidationError(_('Worked days cannot be negative.'))


class DvzPayslipExtension(models.Model):
    _inherit = 'hr.payslip'

    def get_inputs(self, contracts, date_from, date_to):
        """Do not prepopulate zero-valued salary inputs when selecting an employee.

        om_hr_payroll's employee onchange calls get_inputs() to construct its
        Other Inputs rows. Filtering here prevents the unwanted rows from
        being created in the first place, instead of relying on a one2many
        view domain (which does not reliably filter unsaved onchange rows).

        This only affects proposed defaults; saved monthly values and manual
        input-line creation remain available. Manually entered negative corrections
        remain available. Existing confirmed payslips are untouched.
        """
        defaults = super().get_inputs(contracts, date_from, date_to)
        if not isinstance(defaults, (list, tuple)):
            return defaults
        return [
            line for line in defaults
            if not isinstance(line, dict)
            or float(line.get('amount') or 0.0) > 0.000001
        ]

    dvz_monthly_component_ids = fields.One2many('dvz.payslip.component','payslip_id',string='Monthly Allowances and Deductions', copy=False)
    dvz_day_line_ids = fields.One2many('dvz.payslip.workday','payslip_id',string='Attendance / Leave Breakdown', copy=False)
    dvz_opening_paid_salary = fields.Float(string='Opening Paid Salary (PKR)',digits=(16,2))
    dvz_opening_exempt_salary = fields.Float(string='Opening Exempt Salary (PKR)',digits=(16,2))
    dvz_opening_tax_liability = fields.Float(string='Opening Tax Liability (PKR)',digits=(16,2))
    dvz_opening_tax_withheld = fields.Float(string='Opening Tax Withheld (PKR)',digits=(16,2))
    dvz_ytd_taxable_prior = fields.Float(string='Additional YTD Taxable Income (PKR)',digits=(16,2))
    dvz_ytd_withheld_prior = fields.Float(string='Additional YTD Tax Withheld (PKR)',digits=(16,2))
    dvz_remaining_periods = fields.Integer(string='Remaining Payrolls Including Current',default=1)
    dvz_tax_year_id = fields.Many2one('dvz.fbr.tax.year',readonly=True,string='FBR Tax Year')
    dvz_payable_days = fields.Float(readonly=True)
    dvz_period_days = fields.Float(readonly=True)
    dvz_full_basic = fields.Float(readonly=True, string='Full Monthly Basic PKR')
    dvz_prorated_basic = fields.Float(readonly=True, string='Prorated Basic PKR')
    dvz_gross = fields.Float(readonly=True,string='Gross / Preview PKR')
    dvz_allowances = fields.Float(readonly=True,string='Total Allowances PKR')
    dvz_deductions = fields.Float(readonly=True,string='Total Other Deductions PKR')
    dvz_taxable = fields.Float(readonly=True,string='Current Taxable Earnings PKR')
    dvz_annual_salary = fields.Float(readonly=True,string='Annualized Gross Salary (12 Months) PKR')
    dvz_annualized_taxable_12 = fields.Float(readonly=True,string='Annualized Taxable Salary (12 Months) PKR')
    dvz_annual_taxable_salary = fields.Float(readonly=True,string='Annual Taxable Salary PKR')
    dvz_medical_taxable = fields.Float(readonly=True,string='Monthly Taxable after Medical Method PKR')
    dvz_annual_tax = fields.Float(readonly=True,string='Projected FBR Annual Tax PKR')
    dvz_tax_amount = fields.Float(readonly=True,string='Monthly FBR Tax PKR')
    dvz_net = fields.Float(readonly=True,string='Net Preview PKR')
    dvz_review_note = fields.Char(readonly=True)

    def action_dvz_fill_components(self):
        """Copy current employee assignments into THIS draft payslip once; editable monthly."""
        for slip in self:
            if slip.state != 'draft':
                raise UserError(_('Only draft payslips may be updated.'))
            existing = set(slip.dvz_monthly_component_ids.mapped('component_id').ids)
            assignments = self.env['dvz.employee.component'].search([
                ('employee_id','=',slip.employee_id.id),('active','=',True),
                ('date_from','<=',slip.date_to),'|',('date_to','=',False),('date_to','>=',slip.date_from)])
            for a in assignments:
                if a.component_id.id in existing:
                    continue
                # Once is per employee assignment, not per component type.
                if a.recurrence == 'once' and self.env['dvz.payslip.component'].search_count([
                    ('assignment_id','=',a.id), ('payslip_id.state','not in',['draft','cancel'])]):
                    continue
                self.env['dvz.payslip.component'].create({
                    'payslip_id':slip.id,'component_id':a.component_id.id,
                    'assignment_id':a.id,'amount':a.amount})

    def action_dvz_fetch_days(self):
        """Read native om_hr_payroll worked-days lines; unresolved days stay unpaid.

        Native workdays are the authoritative source. Do not overwrite them.
        HR must review classifications for unusual leave types and rest days.
        """
        for slip in self:
            if slip.state != 'draft':
                raise UserError(_('Only draft payslips can refresh worked days.'))
            if not slip.date_from or not slip.date_to:
                raise UserError(_('Select payroll dates first.'))
            period=(slip.date_to-slip.date_from).days+1
            if period<=0:
                raise UserError(_('Invalid payroll dates.'))
            if not 'worked_days_line_ids' in slip._fields:
                raise UserError(_('Payroll module has no worked-days lines.'))
            if not slip.worked_days_line_ids:
                raise UserError(_('No worked-days lines found in om_hr_payroll. Compute native worked days first.'))
            slip.dvz_day_line_ids.unlink()
            used=Decimal('0')
            for native in slip.worked_days_line_ids:
                days=Decimal(str(native.number_of_days or 0))
                if days<=0:
                    continue
                name=(native.name or '').lower(); code=(native.code or '').lower()
                if any(k in name+' '+code for k in ('annual','vacation')):
                    kind='annual'
                elif any(k in name+' '+code for k in ('unpaid','absen','leave without')):
                    kind='absent'
                elif any(k in name+' '+code for k in ('rest','weekend','off day')):
                    kind='rest'
                else:
                    kind='present'
                used+=days
                self.env['dvz.payslip.workday'].create({'payslip_id':slip.id,'kind':kind,'days':float(days),
                       'remarks':'From native workdays: %s (%s). Review classification.'%(native.name,native.code)})
            if used > Decimal(str(period)) + Decimal('0.01'):
                raise UserError(_('Native worked-days exceed calendar period. Check overlapping worked days / leave entries.'))
            difference=Decimal(str(period))-used
            if difference>Decimal('0.01'):
                self.env['dvz.payslip.workday'].create({'payslip_id':slip.id,'kind':'rest','days':float(difference),
                    'remarks':'Unclassified days initially treated as unpaid rest. Verify absences and schedule.'})

    def _dvz_fbr_paid_basic(self, wage, period):
        """Tax base only: use synchronized native ABSENT rows, not legacy days."""
        self.ensure_one()
        if not self.dvz_days_synced:
            raise UserError(_('Synchronize attendance and leave before calculating FBR tax.'))
        # ABSENT is the explicit unpaid-leave code emitted by attendance_sync.
        # Do not reduce salary for weekends, paid annual leave, holidays or
        # unclassified dates. The existing salary rules own the actual deduction.
        absences = [Decimal(str(row.number_of_days or 0))
                    for row in self.worked_days_line_ids if row.code == 'ABSENT']
        if any(not days.is_finite() or days < 0 for days in absences):
            raise UserError(_('Unpaid absence days must be finite and non-negative.'))
        absent = sum(absences, Decimal('0'))
        try:
            basic = salary_after_unpaid_leave(wage, period, absent)
        except ValueError as exc:
            raise UserError(_(str(exc))) from exc
        return basic, Decimal(str(period)) - absent

    def _dvz_calculate_employee_fbr(self):
        for slip in self:
            if slip.state != 'draft':
                raise UserError(_('Calculate only draft payslips.'))
            if not slip.date_from or not slip.date_to:
                raise UserError(_('Select payslip dates first.'))
            period=(slip.date_to-slip.date_from).days+1
            # Salary from native payslip contract where possible; fallback to employee configuration.
            version = slip.version_id if 'version_id' in slip._fields else False
            if not version and 'contract_id' in slip._fields:
                version = slip.contract_id
            wage = dvz_employee_version_wage(slip.employee_id, slip.date_to, version=version)
            if wage<=0:
                raise UserError(_('Set the wage on the employee Employment Version/Contract in the standard Payroll tab.'))
            # Taxable salary reflects the existing unpaid-leave deduction once.
            # Do not change the native BASIC or ABSENT salary rules.
            full_basic=money(wage)
            basic, payable = slip._dvz_fbr_paid_basic(full_basic, period)
            taxable=basic; gross=basic; allowances=Decimal('0'); deductions=Decimal('0')
            one_time_taxable=Decimal('0')
            pf_applied=Decimal('0')
            pf_for_divisor=Decimal('0')
            # Non-gross-based items first, then gross-percentage items to avoid
            # circular calculations and make the applied base predictable.
            component_lines = slip.dvz_monthly_component_ids.sorted(
                key=lambda line: line.component_id.calculation == 'percent_gross')
            for line in component_lines:
                c=line.component_id
                amount=c._dvz_calculate_amount(line.amount, full_basic, basic, gross, payable, period)
                if c.kind=='allowance':
                    gross+=amount; allowances+=amount
                    if c.tax_effect=='taxable':
                        taxable+=amount
                        if line.assignment_id and line.assignment_id.recurrence == 'once':
                            one_time_taxable+=amount
                else:
                    deductions+=amount
                    if c.code == 'PF_EMPLOYEE':
                        pf_applied+=amount
                        if c.tax_effect != 'pretax':
                            pf_for_divisor+=amount
                    if c.tax_effect=='pretax':
                        taxable-=amount
                        if line.assignment_id and line.assignment_id.recurrence == 'once':
                            one_time_taxable-=amount
                line.calculated_amount=float(amount)
            # Include native Employee Benefits once in the FBR preview. The
            # amount/rate and tax treatment are configured on Employment Version.
            # Generated legacy payroll allowance rules are disabled on upgrade.
            if version and hasattr(slip, '_eb_allowance_amount'):
                for key, code in (
                    ('fuel', 'DVZ_FUEL'), ('accommodation', 'DVZ_ACCOMMODATION'),
                    ('travel', 'DVZ_TRAVEL'), ('mobile', 'DVZ_MOBILE'),
                    ('meal', 'DVZ_MEAL'), ('special_duty', 'DVZ_SPECIAL_DUTY'),
                    ('car_maintenance', 'DVZ_CAR_MAINT'), ('medical', 'DVZ_MEDICAL'),
                    ('air_ticket', 'DVZ_AIR_TICKET'),
                ):
                    amount = money(slip._eb_allowance_amount(version, key, code))
                    gross += amount
                    allowances += amount
                    if version['dvz_%s_taxable' % key]:
                        taxable += amount
                        if version['dvz_%s_frequency' % key] == 'once':
                            one_time_taxable += amount
            employee = slip.employee_id
            pf_eligible = employee.dvz_pf_enabled and (not employee.dvz_pf_after_probation or employee.dvz_probation_status == 'confirmed')
            if pf_eligible and not pf_applied:
                pf_for_divisor = money(basic * Decimal(str(employee.dvz_pf_percent)) / 100)
            taxable=max(Decimal('0'),money(taxable))
            medical_taxable = medical_divisor_tax_base(
                taxable, pf_for_divisor, employee.dvz_medical_divisor, employee.dvz_medical_divisor_enabled)
            year=self.env['dvz.fbr.tax.year'].search([
                ('state','=','approved'),('date_from','<=',slip.date_to),('date_to','>=',slip.date_to)],limit=1)
            if not year:
                raise UserError(_('No approved FBR tax year covers the payslip end date. Approve official slabs first.'))
            if slip.dvz_remaining_periods < 1:
                raise UserError(_('Remaining payroll periods must be at least one.'))
            if slip.dvz_opening_exempt_salary>slip.dvz_opening_paid_salary:
                raise UserError(_('Opening exempt salary cannot exceed opening paid salary.'))
            # Current period includes one-time awards. Future projection excludes them.
            recurring_taxable=medical_divisor_tax_base(
                max(Decimal('0'),money(taxable-one_time_taxable)), pf_for_divisor,
                employee.dvz_medical_divisor, employee.dvz_medical_divisor_enabled)
            prior_taxable = money(max(0, slip.dvz_opening_paid_salary - slip.dvz_opening_exempt_salary)) + money(max(0, slip.dvz_ytd_taxable_prior))
            prior_withheld = money(slip.dvz_opening_tax_withheld) + money(slip.dvz_ytd_withheld_prior)
            # For the expressly enabled spreadsheet comparison method, annualize
            # a constant monthly pay over 12 months only when no YTD balances
            # are supplied. Otherwise respect the prior income and remaining
            # payroll periods. Never manufacture historical salary records.
            simple_projection = employee.dvz_medical_divisor_enabled and not prior_taxable and not prior_withheld
            if simple_projection:
                annual = money(medical_taxable + recurring_taxable * 11)
                annual_periods = 12
            else:
                annual = money(prior_taxable + medical_taxable + recurring_taxable * (slip.dvz_remaining_periods - 1))
                annual_periods = slip.dvz_remaining_periods
            tax = progressive_tax(annual, year._get_brackets())
            fixed_amount = employee._dvz_fixed_fbr_amount()
            withheld = fbr_withholding_override(
                monthly_withholding(tax, prior_withheld, annual_periods), fixed_amount)
            net=money(gross-deductions-withheld)
            slip.write({'dvz_tax_year_id':year.id,'dvz_payable_days':float(payable),'dvz_period_days':period,
               'dvz_full_basic':float(full_basic),'dvz_prorated_basic':float(basic),
               'dvz_gross':float(gross),'dvz_allowances':float(allowances),
               'dvz_deductions':float(deductions),'dvz_taxable':float(taxable),
               'dvz_medical_taxable':float(medical_taxable),
               'dvz_annual_taxable_salary':float(annual),
               'dvz_annual_salary':float(money(gross * 12)),
               'dvz_annualized_taxable_12':float(money(medical_taxable * 12)),
               'dvz_annual_tax':float(tax),'dvz_tax_amount':float(withheld),'dvz_net':float(net),
               'dvz_review_note': ('Fixed monthly FBR withholding override; annual liability remains slab-based.'
                                  if fixed_amount is not None else
                                  'FBR tax uses salary after explicit unpaid absence and approved tax slabs.')})
            slip._dvz_put_input('DVZ_FBR', withheld, 'Pakistan FBR Income Tax (PKR)')

    def action_dvz_configure_salary_structure(self):
        """Manager opt-in: link generated DVZ rules to this payslip structure.

        No unrelated salary rule is changed or removed.
        """
        if not self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager'):
            raise UserError(_('Only Payroll Tax Managers can configure salary rules.'))
        if 'hr.salary.rule' not in self.env or 'hr.payroll.structure' not in self.env:
            raise UserError(_('om_hr_payroll salary rules are unavailable.'))
        for slip in self:
            structure = slip.struct_id
            if not structure:
                raise UserError(_('Select the payslip salary structure first.'))
            rules = structure.rule_ids
            net = rules.filtered(lambda r: r.code == 'NET')
            gross = rules.filtered(lambda r: r.code == 'GROSS')
            if not net or not gross:
                raise UserError(_('This structure must include the standard GROSS and NET rules. Verify the payroll structure before enabling the extension.'))
            if min(net.mapped('sequence')) - min(gross.mapped('sequence')) <= 1:
                raise UserError(_('No sequence is available between GROSS and NET for the FBR tax deduction.'))
            basic_rules = rules.filtered(lambda r: r.code == 'BASIC')
            if not basic_rules:
                raise UserError(_('This structure must include a native BASIC salary rule.'))
            basic_sequence = max(basic_rules.mapped('sequence'))
            gross_sequence = min(gross.mapped('sequence'))
            if basic_sequence + 1 >= gross_sequence:
                raise UserError(_('No safe sequence exists between native BASIC and GROSS rules.'))
            tax_sequence = (min(gross.mapped('sequence')) + min(net.mapped('sequence'))) // 2
            specs = [
                ('DVZ_FBR','Pakistan FBR Income Tax',tax_sequence,'DED','result = -payslip.dvz_tax_amount'),
            ]
            for legacy in rules.filtered(lambda r: r.code in ('DVZ_BASIC_ADJ', 'DVZ_ALW', 'DVZ_DED')):
                legacy.write({'amount_python_compute': 'result = 0.0', 'name': 'Legacy Basic Adjustment (Disabled)'})
            for code, name, seq, cat, expression in specs:
                matches = rules.filtered(lambda r: r.code == code)
                if matches:
                    matches.write({'name': name, 'amount_select': 'code',
                        'amount_python_compute': expression})
                    continue
                if self.env['hr.salary.rule'].search_count([('code','=',code),('id','in',rules.ids)]):
                    continue
                category=self.env['hr.salary.rule.category'].search([('code','=',cat)],limit=1)
                if not category:
                    raise UserError(_('Missing salary rule category: %s')%cat)
                rule=self.env['hr.salary.rule'].create({
                    'name':name,'code':code,'sequence':seq,'category_id':category.id,
                    'condition_select':'none','amount_select':'code',
                    'amount_python_compute':expression,
                })
                structure.write({'rule_ids':[(4,rule.id)]})

    @api.onchange('employee_id', 'date_from', 'date_to')
    def _dvz_onchange_pay_period(self):
        """Preview actual Worked Days on employee/period change, no DB writes.

        Native om_hr_payroll onchange may add default rows; these are replaced.
        Monthly input values entered by HR are not silently overwritten.
        """
        for slip in self:
            slip.dvz_days_synced = False
            if not slip.employee_id or not slip.date_from or not slip.date_to:
                continue
            try:
                counts = slip._dvz_attendance_snapshot()
                if counts is not None:
                    # Odoo 19 requires an employment version on native work rows.
                    # Do not replace rows while the selection is incomplete.
                    if 'version_id' in slip._fields and not slip.version_id:
                        continue
                    vals = slip._dvz_worked_vals(counts)
                    slip.worked_days_line_ids = [(5, 0, 0)] + [(0, 0, item) for item in vals]
                    slip.dvz_attendance_days = counts.get('PRESENT', 0.0)

                    slip.dvz_annual_days = counts.get('ANNUAL', 0.0)

                    slip.dvz_rest_days = counts.get('WEEKENDS', 0.0)

                    slip.dvz_public_holiday_days = counts.get(
                        'PUBLIC_HOLIDAY', 0.0
                    )

                    slip.dvz_absent_days = counts.get('ABSENT', 0.0)
                    # Only the server-side Compute Sheet action makes this verified.
            except UserError as exc:
                slip.worked_days_line_ids = [(5, 0, 0)]
                return {'warning': {'title': _('Attendance needs review'), 'message': str(exc)}}
            # Present only entered amounts, not zero placeholders.
            # Changes here are in-memory on the draft form only.
            positive = slip.input_line_ids.filtered(lambda l: l.amount != 0)
            if len(positive) != len(slip.input_line_ids):
                slip.input_line_ids = positive

    def compute_sheet(self):
        """One-click flow: sync evidence, load nonzero defaults, calculate tax,
        then run the unchanged om_hr_payroll Compute Sheet engine.
        """
        for slip in self:
            if slip.state != 'draft':
                continue
            slip.action_dvz_sync_attendance()
            # Employee Benefits is the authoritative benefit source.
            # Old payroll-component assignments remain stored for audit, not auto-loaded.
            slip._dvz_remove_zero_input_placeholders()
            # Pakistan payroll needs a configured FBR rule; never silently
            # compute a zero-tax payslip when its rule is missing.
            nationality = slip.employee_id.country_id.code if slip.employee_id and slip.employee_id.country_id else False
            if nationality == 'PK':
                if not slip.struct_id:
                    raise UserError(_('Select a payroll salary structure before computing Pakistan income tax.'))

                slip._dvz_calculate_employee_fbr()
        result = super().compute_sheet()
        # Native BASIC stays untouched; optional DVZ_BASIC_ADJ reconciles it to prorated basic.
        return result

    def dvz_salary_rule_allowances(self):
        self.ensure_one()
        return self.dvz_allowances

    def dvz_salary_rule_deductions(self):
        self.ensure_one()
        return self.dvz_deductions

    def dvz_salary_rule_tax(self):
        self.ensure_one()
        return self.dvz_tax_amount
