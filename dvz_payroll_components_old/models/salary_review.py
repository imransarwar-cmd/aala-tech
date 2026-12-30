"""Approved salary reviews create effective-dated native Odoo 19 versions."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class EmployeeSalaryReview(models.Model):
    _name = 'dvz.employee.salary.review'
    _description = 'Employee Salary Review'
    _order = 'effective_date desc, id desc'
    _rec_name = 'employee_id'

    @api.depends('employee_id.name', 'review_type')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s — %s' % (rec.employee_id.name or _('Employee'), dict(rec._fields['review_type'].selection).get(rec.review_type, _('Salary Review')))


    employee_id = fields.Many2one('hr.employee', required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', related='employee_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one('res.currency', related='employee_id.dvz_payroll_currency_id', readonly=True)
    review_type = fields.Selection([
        ('joining', 'Joining / Starting Salary'), ('probation', 'Probation Confirmation'), ('annual', 'Annual Increment'),
        ('promotion', 'Promotion'), ('revision', 'Salary Revision')], required=True, default='probation')
    effective_date = fields.Date(required=True, default=fields.Date.context_today)
    current_wage = fields.Monetary(currency_field='currency_id', readonly=True,
                                   help='Wage at the time this request was created; for comparison only.')
    proposed_wage = fields.Monetary(currency_field='currency_id', required=True)
    increase_amount = fields.Monetary(currency_field='currency_id', compute='_compute_increase')
    increase_percent = fields.Float(compute='_compute_increase', digits=(16, 2))
    reason = fields.Text(string='Review Justification')
    state = fields.Selection([
        ('draft', 'Draft'), ('pending', 'Pending Approval'),
        ('approved', 'Approved – Scheduled'), ('applied', 'Applied'), ('rejected', 'Rejected')],
        default='draft', required=True, tracking=False, index=True)
    requested_by = fields.Many2one('res.users', readonly=True)
    requested_on = fields.Datetime(readonly=True)
    decided_by = fields.Many2one('res.users', readonly=True)
    decided_on = fields.Datetime(readonly=True)
    decision_remark = fields.Text(readonly=True)
    employment_version_id = fields.Many2one('hr.version', string='Applied Employment Version', readonly=True, copy=False, ondelete='restrict')
    applied_on = fields.Datetime(readonly=True, copy=False)

    @api.depends('current_wage', 'proposed_wage')
    def _compute_increase(self):
        for rec in self:
            rec.increase_amount = rec.proposed_wage - rec.current_wage
            rec.increase_percent = (100 * rec.increase_amount / rec.current_wage) if rec.current_wage else 0

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'current_wage' not in vals and vals.get('employee_id'):
                employee = self.env['hr.employee'].browse(vals['employee_id'])
                from .payroll import dvz_employee_version_wage
                try:
                    vals['current_wage'] = dvz_employee_version_wage(employee, vals.get('effective_date'))
                except UserError:
                    vals['current_wage'] = 0
        return super().create(vals_list)

    @api.constrains('proposed_wage', 'effective_date')
    def _validate_salary(self):
        for rec in self:
            if rec.proposed_wage <= 0:
                raise ValidationError(_('Proposed wage must be greater than zero.'))

    def write(self, vals):
        protected = {'employee_id', 'current_wage', 'proposed_wage', 'effective_date', 'review_type', 'reason'}
        if protected.intersection(vals) and any(r.state != 'draft' for r in self):
            raise UserError(_('Return the review to Draft before changing its salary details.'))
        if 'state' in vals and not self.env.su and not self.env.context.get('dvz_review_workflow'):
            raise AccessError(_('Use the Salary Review workflow buttons to change the approval status.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.state != 'draft' for rec in self):
            raise UserError(_('Only draft reviews may be deleted.'))
        return super().unlink()

    def action_submit(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only Draft reviews can be submitted.'))
            if not rec.reason:
                raise UserError(_('Enter the reason for the salary review before submitting.'))
            rec.with_context(dvz_review_workflow=True).write({
                'state': 'pending', 'requested_by': self.env.user.id,
                'requested_on': fields.Datetime.now()})
        return True

    def _check_approver(self):
        if not (self.env.user.has_group('hr.group_hr_manager') or
                self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager')):
            raise AccessError(_('Only an HR Administrator or Payroll Manager may decide salary reviews.'))

    def _decision_wizard(self, decision):
        self.ensure_one()
        self._check_approver()
        if self.state != 'pending':
            raise UserError(_('Only Pending Approval reviews may be approved or rejected.'))
        return {
            'type': 'ir.actions.act_window', 'name': _('Confirm Salary Review Decision'),
            'res_model': 'dvz.salary.review.decision', 'view_mode': 'form',
            'target': 'new', 'context': {
                'default_review_id': self.id, 'default_decision': decision,
            },
        }

    def action_approve_prompt(self):
        return self._decision_wizard('approve')

    def action_reject_prompt(self):
        return self._decision_wizard('reject')

    def _create_scheduled_employment_version(self):
        """Create a native version at approval, never overwrite a historic wage.

        Native create_version() is intentionally used: direct employee.wage writes
        would retroactively alter the current version instead of splitting dates.
        The approval wizard is the only caller and validates approver membership.
        """
        self.ensure_one()
        if self.employment_version_id:
            return self.employment_version_id
        employee = self.employee_id
        if employee.company_id not in self.env.companies:
            raise AccessError(_('Switch to the employee company to approve this salary review.'))
        if not hasattr(employee, 'create_version') or 'hr.version' not in self.env:
            raise UserError(_('Odoo 19 native employment versions are required for automatic salary changes.'))
        effective_date = fields.Date.to_date(self.effective_date)
        if effective_date < fields.Date.today():
            raise UserError(_('The effective date is in the past. Use today or a future date, and process historical arrears through payroll correction.'))
        existing = self.env['hr.version'].sudo().with_context(active_test=False).search([
            ('employee_id', '=', employee.id), ('date_version', '=', effective_date)
        ], limit=1)
        if existing:
            raise UserError(_(
                'An Employment Version already exists on %s. Odoo does not overwrite '
                'an existing version automatically. Choose a different effective date '
                'or review the existing Employment Version first.') % self.effective_date)
        if self.proposed_wage <= 0:
            raise ValidationError(_('New wage must be greater than zero.'))
        # Authorization has already been checked by the decision wizard; use
        # elevated native write rights only for the version creation itself.
        version = employee.sudo().with_context(dvz_salary_review_version=True).create_version({
            'date_version': effective_date,
            'wage': self.proposed_wage,
        })
        if not version or version.date_version != effective_date or abs(version.wage - self.proposed_wage) > 0.005:
            raise UserError(_('Odoo did not create the requested salary version. Approval was not saved.'))
        return version

    @api.model
    def _cron_activate_salary_reviews(self):
        """Daily safety check after the native Odoo current-version rollover.

        The wage was scheduled at approval time; cron never edits wages.
        Retrying is idempotent and preserves native salary history.
        """
        today = fields.Date.today()
        reviews = self.sudo().search([
            ('state', '=', 'approved'), ('effective_date', '<=', today),
        ])
        for review in reviews:
            employee = review.employee_id
            if not employee.exists():
                continue
            employee._compute_current_version_id()
            version = review.employment_version_id
            zero_raise = (review.review_type == 'probation' and not version and
                          abs(review.proposed_wage - review.current_wage) < 0.005)
            if zero_raise or (version.exists() and version.active and
                    version.employee_id == employee and
                    version.date_version <= today):
                # A more recent valid employment version may already be current.
                # The approved historical change was still applied on its date.
                review.with_context(dvz_review_workflow=True).write({
                    'state': 'applied', 'applied_on': fields.Datetime.now(),
                })
                if review.review_type == 'probation':
                    employee.write({'dvz_probation_status': 'confirmed'})
        return True

    def action_return_draft(self):
        self._check_approver()
        for rec in self:
            if rec.state != 'rejected':
                raise UserError(_('Only rejected reviews can be returned to Draft.'))
            rec.with_context(dvz_review_workflow=True).write({'state': 'draft'})
        return True


class SalaryReviewDecision(models.TransientModel):
    _name = 'dvz.salary.review.decision'
    _description = 'Confirm Salary Review Approval or Rejection'

    review_id = fields.Many2one('dvz.employee.salary.review', required=True, readonly=True)
    employee_id = fields.Many2one('hr.employee', related='review_id.employee_id', readonly=True)
    review_type = fields.Selection(related='review_id.review_type', readonly=True)
    effective_date = fields.Date(related='review_id.effective_date', readonly=True)
    currency_id = fields.Many2one('res.currency', related='review_id.currency_id', readonly=True)
    current_wage = fields.Monetary(related='review_id.current_wage', currency_field='currency_id', readonly=True)
    proposed_wage = fields.Monetary(related='review_id.proposed_wage', currency_field='currency_id', readonly=True)
    decision = fields.Selection([('approve', 'Approve'), ('reject', 'Reject')], required=True, readonly=True)
    remark = fields.Text(string='Decision Remarks')

    def action_confirm(self):
        self.ensure_one()
        review = self.review_id
        review._check_approver()
        if review.state != 'pending':
            raise UserError(_('The review has already been processed. Refresh the form.'))
        if self.decision == 'reject' and not (self.remark or '').strip():
            raise ValidationError(_('Please enter a rejection reason.'))
        values = {
            'state': 'approved' if self.decision == 'approve' else 'rejected',
            'decided_by': self.env.user.id, 'decided_on': fields.Datetime.now(),
            'decision_remark': self.remark,
        }
        if self.decision == 'approve':
            # Create the dated wage version in the same transaction as approval.
            # If creation fails, the entire popup action rolls back.
            # Confirmation without a raise should not create a duplicate employment version.
            no_raise_confirmation = (review.review_type == 'probation' and
                                     abs(review.proposed_wage - review.current_wage) < 0.005)
            if not no_raise_confirmation:
                version = review._create_scheduled_employment_version()
                values['employment_version_id'] = version.id
            if review.effective_date <= fields.Date.today():
                review.employee_id._compute_current_version_id()
                values['state'] = 'applied'
                values['applied_on'] = fields.Datetime.now()
                if review.review_type == 'probation':
                    review.employee_id.write({'dvz_probation_status': 'confirmed'})
        review.with_context(dvz_review_workflow=True).write(values)
        return {'type': 'ir.actions.act_window_close'}


class ProbationConfirmation(models.TransientModel):
    _name = 'dvz.probation.confirm'
    _description = 'Confirm Probation and Request Salary Review'

    employee_id = fields.Many2one('hr.employee', required=True, readonly=True)
    effective_date = fields.Date(required=True)
    proposed_wage = fields.Monetary(required=True, currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', related='employee_id.dvz_payroll_currency_id')
    remarks = fields.Text(string='Review Justification', required=True)

    def action_confirm(self):
        self.ensure_one()
        employee = self.employee_id
        if employee.dvz_probation_status not in ('probation', 'extended'):
            raise UserError(_('Employee probation is already completed or not started.'))
        if self.proposed_wage <= 0 or not (self.remarks or '').strip():
            raise ValidationError(_('Enter a positive wage and the review justification.'))
        if self.effective_date < fields.Date.today():
            raise ValidationError(_('Choose today or a future effective date.'))
        pending = self.env['dvz.employee.salary.review'].search([
            ('employee_id', '=', employee.id),
            ('review_type', '=', 'probation'), ('state', 'in', ['draft', 'pending', 'approved']),
        ], limit=1)
        if pending:
            raise UserError(_('A probation review is already open. Review that request instead.'))
        from .payroll import dvz_employee_version_wage
        old = dvz_employee_version_wage(employee, fields.Date.today())
        if old <= 0:
            raise UserError(_('Set a positive native Wage before confirming probation.'))
        review = self.env['dvz.employee.salary.review'].create({
            'employee_id': employee.id, 'review_type': 'probation',
            'current_wage': old, 'proposed_wage': self.proposed_wage,
            'effective_date': self.effective_date, 'reason': self.remarks,
        })
        review.action_submit()
        return {'type': 'ir.actions.act_window_close'}
