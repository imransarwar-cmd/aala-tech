"""Simple Odoo 19 Community payslip input integration.

Uses the existing om_hr_payroll Other Inputs and Worked Days tables.
No additional payslip page, payroll batch, or independent salary calculation model.
"""
from decimal import Decimal
from odoo import api, models, _
from odoo.exceptions import UserError
from .tax_math import money, progressive_tax, monthly_withholding, fbr_withholding_override
from .payroll import dvz_employee_version_wage

# Control entries are balances/parameters, not salary earnings.
OPENING = {
    'DVZ_OPEN_PAID_SALARY': 'dvz_opening_paid_salary',
    'DVZ_OPEN_EXEMPT_SALARY': 'dvz_opening_exempt_salary',
    'DVZ_OPEN_TAX': 'dvz_opening_tax_liability',
    'DVZ_OPEN_WITHHELD': 'dvz_opening_tax_withheld',
    'DVZ_YTD_TAXABLE': 'dvz_ytd_taxable_prior',
    'DVZ_YTD_WITHHELD': 'dvz_ytd_withheld_prior',
    'DVZ_REMAINING_PERIODS': 'dvz_remaining_periods',
}
NON_MONETARY = {'DVZ_LEAVE_DAYS', 'DVZ_OT_HOURS', 'DVZ_NOTICE_DAYS'}
CODE_ALIASES = {
    'DVZ_PF': 'PF_EMPLOYEE',
    'DVZ_ADVANCE': 'ADVANCE_ADJ',
    'DVZ_LEAVE_ENCASH': 'LEAVE_ENCASH',
}


class PayslipNativeInputs(models.Model):
    _inherit = 'hr.payslip'

    def _dvz_input_amounts(self):
        self.ensure_one()
        amounts = {}
        for row in self.input_line_ids:
            if row.code:
                amounts[row.code] = amounts.get(row.code, Decimal('0')) + Decimal(str(row.amount or 0))
        return amounts

    def _dvz_put_input(self, code, amount, title):
        self.ensure_one()
        matches = self.input_line_ids.filtered(lambda r: r.code == code)
        if len(matches) > 1:
            raise UserError(_('Duplicate Other Input code %s: merge the lines before calculating.') % code)
        if matches:
            if not amount and code == 'DVZ_FBR':
                matches.unlink()
            else:
                matches.write({'amount': float(amount)})
            return
        # Do not insert placeholder rows with zero amounts.
        if not amount:
            return
        vals = {'payslip_id': self.id, 'name': title, 'code': code, 'amount': float(amount)}
        vals.update(self._dvz_version_vals('hr.payslip.input'))
        self.env['hr.payslip.input'].create(vals)

    def action_dvz_fill_components(self):
        """Load employee defaults into Other Inputs, without overwriting monthly edits."""
        for slip in self:
            if slip.state != 'draft':
                raise UserError(_('Only draft payslips can receive monthly inputs.'))
            if not slip.date_from or not slip.date_to:
                raise UserError(_('Select the payslip dates first.'))
            existing = set(slip.input_line_ids.mapped('code'))
            assignments = self.env['dvz.employee.component'].search([
                ('employee_id', '=', slip.employee_id.id), ('active', '=', True),
                ('date_from', '<=', slip.date_to), '|',
                ('date_to', '=', False), ('date_to', '>=', slip.date_from),
            ])
            for entry in assignments:
                code = entry.component_id.code
                code = code if code.startswith('DVZ_') else 'DVZ_' + code
                if code in existing or not entry.amount:
                    continue
                if entry.recurrence == 'once' and self.env['hr.payslip.input'].search_count([
                    ('code', '=', code),
                    ('payslip_id.employee_id', '=', slip.employee_id.id),
                    ('payslip_id.state', 'not in', ['draft', 'cancel']),
                ]):
                    continue
                slip._dvz_put_input(code, entry.amount, entry.component_id.name)
                existing.add(code)
            # Optional opening fields, editable in the native Other Inputs list.
            for code, title in [
                ('DVZ_OPEN_PAID_SALARY', 'Opening Paid Salary (PKR)'),
                ('DVZ_OPEN_EXEMPT_SALARY', 'Opening Exempt Salary (PKR)'),
                ('DVZ_OPEN_TAX', 'Opening Tax Liability (PKR; reference only)'),
                ('DVZ_OPEN_WITHHELD', 'Opening Tax Already Withheld (PKR)'),
                ('DVZ_YTD_TAXABLE', 'Additional YTD Taxable Income (PKR)'),
                ('DVZ_YTD_WITHHELD', 'Additional YTD Tax Withheld (PKR)'),
            ]:
                val = getattr(slip, OPENING[code], 0) or 0
                if code not in existing and val:
                    slip._dvz_put_input(code, val, title)

    def _dvz_remove_zero_input_placeholders(self):
        """Remove zero-value draft placeholders only; never touch positive inputs."""
        for slip in self:
            if slip.state == 'draft':
                slip.input_line_ids.filtered(lambda line: not line.amount).unlink()

    def action_dvz_calculate(self):
        """Calculate FBR withholding using native Other Inputs and Worked Days.

        Never inserts a second allowance/deduction in the payroll; the native
        salary rules remain responsible for paying the entered inputs.
        """
        for slip in self:
            if slip.state != 'draft':
                raise UserError(_('Recompute tax only on draft payslips.'))
            if not slip.date_from or not slip.date_to:
                raise UserError(_('Set payslip dates first.'))
            period = (slip.date_to - slip.date_from).days + 1
            if period <= 0:
                raise UserError(_('Invalid payroll dates.'))
            if not slip.dvz_days_synced:
                raise UserError(_('Default Worked Days are not verified. Click Sync Attendance & Leave before computing payroll.'))
            native_days = slip.worked_days_line_ids
            if not native_days:
                raise UserError(_('Compute worked days in the standard payroll form first.'))
            paid = Decimal('0')
            attendance = Decimal('0')
            for work in native_days:
                days = Decimal(str(work.number_of_days or 0))
                if days < 0:
                    raise UserError(_('Native worked days contain a negative quantity.'))
                if work.code not in ('PRESENT', 'ANNUAL', 'REST', 'ABSENT', 'WEEKENDS', 'PUBLIC_HOLIDAY'):
                    raise UserError(_('Unverified worked-days code %s. Attendance must be synchronized before tax calculation.') % (work.code or '?'))
                if work.code in ('PRESENT', 'ANNUAL'):
                    paid += days
                if work.code == 'PRESENT':
                    attendance += days
            total_days = sum(Decimal(str(w.number_of_days or 0)) for w in native_days)
            if abs(total_days - Decimal(str(period))) > Decimal('0.02'):
                raise UserError(_('Worked Days do not reconcile with payroll period. Refresh attendance before calculating tax.'))
            if paid > Decimal(str(period)) + Decimal('0.01'):
                raise UserError(_('Worked Days exceed calendar period; check duplicate work entries.'))
            if paid < 0:
                raise UserError(_('Payable days cannot be negative.'))
            version = slip.version_id if 'version_id' in slip._fields else False
            if not version and 'contract_id' in slip._fields:
                version = slip.contract_id
            wage = dvz_employee_version_wage(slip.employee_id, slip.date_to, version=version)
            if not wage or wage <= 0:
                raise UserError(_('Configure the employee salary / contract wage first.'))
            # Use contract wage as the reference for tax and percentage components.
            # Never prorate BASIC here; the native salary structure owns BASIC.
            basic = money(Decimal(str(wage)))
            amounts = slip._dvz_input_amounts()
            def opening(code):
                if code in amounts:
                    return amounts[code]
                return Decimal(str(getattr(slip, OPENING[code], 0) or 0))

            # Keep full BASIC as the existing reference for percentage inputs;
            # only the current taxable/gross salary preview is reduced for absence.
            paid_basic, tax_payable_days = slip._dvz_fbr_paid_basic(basic, period)
            gross = taxable = paid_basic
            allowances = deductions = Decimal('0')
            configured = self.env['dvz.payroll.component'].search([('active', '=', True)])
            by_code = {c.code: c for c in configured}
            unconfigured = []
            for code, raw in amounts.items():
                if not code.startswith('DVZ_') or code == 'DVZ_FBR' or code in OPENING or code in NON_MONETARY:
                    continue
                key = CODE_ALIASES.get(code, code[4:])
                component = by_code.get(code) or by_code.get(key)
                if not component:
                    if raw:
                        unconfigured.append(code)
                    continue
                value = money(raw)
                if component.calculation == 'percent_basic':
                    value = money(basic * value / Decimal('100'))
                if component.proration and component.calculation == 'fixed':
                    value = money(value * paid / Decimal(str(period)))
                if component.kind == 'allowance':
                    gross += value
                    allowances += value
                    if component.tax_effect == 'taxable':
                        taxable += value
                else:
                    deductions += value
                    if component.tax_effect == 'pretax':
                        taxable -= value
            if unconfigured:
                raise UserError(_('Missing tax configuration for Other Input codes: %s') % ', '.join(sorted(unconfigured)))
            taxable = max(Decimal('0'), money(taxable))
            year = self.env['dvz.fbr.tax.year'].search([
                ('state', '=', 'approved'),
                ('date_from', '<=', slip.date_to), ('date_to', '>=', slip.date_to),
            ], limit=1)
            if not year:
                raise UserError(_('Approve the applicable Pakistan FBR tax-year slab record first.'))
            previous_salary = opening('DVZ_OPEN_PAID_SALARY')
            exempt = opening('DVZ_OPEN_EXEMPT_SALARY')
            if previous_salary < exempt:
                raise UserError(_('Opening exempt salary cannot exceed opening paid salary.'))
            if 'DVZ_REMAINING_PERIODS' in amounts and amounts['DVZ_REMAINING_PERIODS']:
                remaining = int(amounts['DVZ_REMAINING_PERIODS'])
            else:
                remaining = (year.date_to.year - slip.date_to.year) * 12 + year.date_to.month - slip.date_to.month + 1
            if remaining < 1:
                raise UserError(_('Remaining payroll periods must be at least one.'))
            annual = money(previous_salary - exempt + opening('DVZ_YTD_TAXABLE') + taxable * remaining)
            annual_tax = progressive_tax(annual, year._get_brackets())
            prior_withheld = opening('DVZ_OPEN_WITHHELD') + opening('DVZ_YTD_WITHHELD')
            fixed_amount = slip.employee_id._dvz_fixed_fbr_amount()
            withheld = fbr_withholding_override(
                monthly_withholding(annual_tax, prior_withheld, remaining), fixed_amount)
            # Opening tax LIABILITY remains informational and is not subtracted twice.
            slip.write({
                'dvz_tax_year_id': year.id, 'dvz_period_days': period,
                'dvz_payable_days': float(tax_payable_days), 'dvz_gross': float(money(gross)),
                'dvz_full_basic': float(basic), 'dvz_prorated_basic': float(paid_basic),
                'dvz_allowances': float(money(allowances)), 'dvz_deductions': float(money(deductions)),
                'dvz_taxable': float(taxable), 'dvz_annual_tax': float(annual_tax),
                'dvz_tax_amount': float(withheld), 'dvz_net': float(money(gross - deductions - withheld)),
                'dvz_review_note': ('Fixed monthly FBR withholding override; annual liability remains slab-based.'
                                    if fixed_amount is not None else
                                    'Tax uses native contract wage after explicit unpaid absence. Check configured component proration.'),
            })
            slip._dvz_put_input('DVZ_FBR', withheld, 'Pakistan FBR Income Tax (PKR)')

    @staticmethod
    def _dvz_salary_rule_expression(code, deduction=False):
        """Use native payslip inputs, not the legacy BrowsableObject.get API.

        This supports zero, multiple input rows and missing input codes.
        The generated Python is evaluated by om_hr_payroll's safe_eval.
        """
        if not code.startswith('DVZ_') or not code.replace('_', '').isalnum():
            raise UserError(_('Invalid payroll component code: %s') % code)
        statement = (
            "result = 0.0\n"
            "for line in payslip.input_line_ids:\n"
            "    if line.code == %r:\n"
            "        result += (line.amount or 0.0)" % code
        )
        return statement + ("\nresult = -result" if deduction else "")

    def action_dvz_configure_salary_structure(self):
        """Explicit one-time manager setup; never overwrite existing salary rules.

        Each monthly Other Input is paid by the SAME-CODE salary rule.
        The tax input is auto-calculated before standard Compute Sheet.
        """
        if not (self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager')
                or self.env.user.has_group('hr.group_hr_manager')
                or self.env.user.has_group('base.group_system')):
            raise UserError(_('Only Payroll Tax Managers may configure salary rules.'))
        salary_rules = self.env['hr.salary.rule']
        for slip in self:
            structure = slip.struct_id
            if not structure:
                raise UserError(_('Select a salary structure first.'))
            existing = structure.rule_ids
            legacy = existing.filtered(lambda r: r.code in ('DVZ_ALW', 'DVZ_DED', 'DVZ_UNPAID'))
            if legacy:
                raise UserError(_(
                    'This salary structure already contains older aggregate component or unpaid-day rules. '
                    'Review and reconcile those rules first to prevent double payment or double deductions: %s'
                ) % ', '.join(legacy.mapped('code')))
            gross = existing.filtered(lambda r: r.code == 'GROSS')
            net = existing.filtered(lambda r: r.code == 'NET')
            if not gross or not net:
                raise UserError(_('Salary structure needs GROSS and NET rules before configuring components.'))
            gross_seq = min(gross.mapped('sequence'))
            net_seq = min(net.mapped('sequence'))
            basic = existing.filtered(lambda r: r.code in ('BASIC', 'BASIC_SALARY'))
            basic_seq = max(basic.mapped('sequence')) if basic else 0
            if not (basic_seq + 1 < gross_seq and gross_seq + 1 < net_seq):
                raise UserError(_('Cannot safely fit component rules between BASIC, GROSS and NET sequences. Review your salary structure.'))
            allowance_seq = (basic_seq + gross_seq)//2
            deduction_seq = (gross_seq + net_seq)//2
            specs = []
            components = self.env['dvz.payroll.component'].search([('active', '=', True)])
            alias = {'PF_EMPLOYEE': 'DVZ_PF', 'ADVANCE_ADJ': 'DVZ_ADVANCE'}
            for c in components:
                code = alias.get(c.code, c.code if c.code.startswith('DVZ_') else 'DVZ_' + c.code)
                if code in existing.mapped('code'):
                    continue
                sign = '-' if c.kind == 'deduction' else ''
                specs.append((code, c.name, deduction_seq if sign else allowance_seq,
                              'DED' if sign else 'ALW',
                              self._dvz_salary_rule_expression(code, bool(sign))))
            if 'DVZ_FBR' not in existing.mapped('code'):
                specs.append(('DVZ_FBR', 'Pakistan FBR Income Tax', deduction_seq + 1,
                              'DED', self._dvz_salary_rule_expression('DVZ_FBR', True)))
            for code, name, seq, cat_code, expression in specs:
                category = self.env['hr.salary.rule.category'].search([('code', '=', cat_code)], limit=1)
                if not category:
                    raise UserError(_('Missing salary rule category %s. No changes saved.') % cat_code)
                rule = salary_rules.create({
                    'name': name, 'code': code, 'sequence': seq,
                    'category_id': category.id, 'condition_select': 'none',
                    'amount_select': 'code', 'amount_python_compute': expression,
                })
                structure.write({'rule_ids': [(4, rule.id)]})

    def action_dvz_fetch_days(self):
        """Worked Days are maintained in om_hr_payroll; do not copy or mutate."""
        return True
