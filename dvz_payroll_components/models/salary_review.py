"""Employee salary review approvals (no unapproved native wage writes)."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class EmployeeSalaryReview(models.Model):
    _name = 'dvz.employee.salary.review'
    _description = 'Employee Salary Review'
    _order = 'effective_date desc, id desc'

    employee_id = fields.Many2one('hr.employee', required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', related='employee_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one('res.currency', related='employee_id.dvz_payroll_currency_id', readonly=True)
    review_type = fields.Selection([
        ('probation', 'Probation Confirmation'), ('annual', 'Annual Increment'),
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
        ('approved', 'Approved – Scheduled'), ('rejected', 'Rejected')],
        default='draft', required=True, tracking=False, index=True)
    requested_by = fields.Many2one('res.users', readonly=True)
    requested_on = fields.Datetime(readonly=True)
    decided_by = fields.Many2one('res.users', readonly=True)
    decided_on = fields.Datetime(readonly=True)
    decision_remark = fields.Text(readonly=True)

    @api.depends('current_wage', 'proposed_wage')
    def _compute_increase(self):
        for rec in self:
            rec.increase_amount = rec.proposed_wage - rec.current_wage
            rec.increase_percent = (100 * rec.increase_amount / rec.current_wage) if rec.current_wage else 0

    @api.onchange('employee_id', 'review_type')
    def _onchange_salary_defaults(self):
        for rec in self:
            if not rec.employee_id:
                continue
            from .payroll import dvz_employee_version_wage
            try:
                rec.current_wage = dvz_employee_version_wage(rec.employee_id, fields.Date.context_today(rec.employee_id))
            except UserError:
                rec.current_wage = 0.0
            if rec.review_type == 'probation':
                if rec.employee_id.dvz_confirmed_salary > 0:
                    rec.proposed_wage = rec.employee_id.dvz_confirmed_salary
                if rec.employee_id.dvz_probation_end:
                    from datetime import timedelta
                    rec.effective_date = rec.employee_id.dvz_probation_end + timedelta(days=1)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('employee_id') and vals.get('review_type', 'probation') == 'probation':
                employee = self.env['hr.employee'].browse(vals['employee_id'])
                if 'proposed_wage' not in vals and employee.dvz_confirmed_salary > 0:
                    vals['proposed_wage'] = employee.dvz_confirmed_salary
                if 'effective_date' not in vals and employee.dvz_probation_end:
                    from datetime import timedelta
                    vals['effective_date'] = employee.dvz_probation_end + timedelta(days=1)
            if 'current_wage' not in vals and vals.get('employee_id'):
                employee = self.env['hr.employee'].browse(vals['employee_id'])
                from .payroll import dvz_employee_version_wage
                try:
                    vals['current_wage'] = dvz_employee_version_wage(employee, fields.Date.context_today(employee))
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
        review.with_context(dvz_review_workflow=True).write({
            'state': 'approved' if self.decision == 'approve' else 'rejected',
            'decided_by': self.env.user.id, 'decided_on': fields.Datetime.now(),
            'decision_remark': self.remark,
        })
        # An approved proposal is a scheduled decision, NOT a change to Odoo Wage.
        # Native effective-dated employment changes must be applied separately.
        return {'type': 'ir.actions.client', 'tag': 'reload'}
