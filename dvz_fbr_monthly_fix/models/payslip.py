from odoo import api, fields, models, _
from odoo.exceptions import UserError
from ..rule_support import configure_fbr_rule


class HrPayslipMonthlyFbrFix(models.Model):
    _inherit = 'hr.payslip'

    at_fbr_salary_line = fields.Float(
        string='FBR Deduction on Payslip', compute='_compute_at_fbr_diagnostics',
        digits=(16, 2), help='Actual DVZ_FBR salary-rule line total, not the estimate.')
    at_fbr_rule_linked = fields.Boolean(
        string='FBR Rule Linked', compute='_compute_at_fbr_diagnostics')

    @api.depends('line_ids.total', 'line_ids.code', 'struct_id')
    def _compute_at_fbr_diagnostics(self):
        for slip in self:
            slip.at_fbr_rule_linked = bool(slip.struct_id and slip.struct_id.rule_ids.filtered(lambda r: r.code == 'DVZ_FBR'))
            slip.at_fbr_salary_line = sum(
                slip.line_ids.filtered(lambda line: line.code == 'DVZ_FBR').mapped('total'))

    def action_at_ensure_fbr_rule(self):
        if not (self.env.user.has_group('hr.group_hr_manager') or
                self.env.user.has_group('dvz_payroll_components.group_dvz_payroll_tax_manager') or
                self.env.user.has_group('base.group_system')):
            raise UserError(_('Only HR Administrators, Payroll Tax Managers or system administrators may configure FBR salary rules.'))
        for slip in self:
            if slip.state != 'draft':
                raise UserError(_('Configure FBR rules on draft payslips only.'))
            if not slip.struct_id:
                raise UserError(_('Select a salary structure first.'))
            configure_fbr_rule(self.env, slip.struct_id)
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('FBR Rule Ready'),
                           'message': _('Click Compute Sheet to calculate and display monthly FBR withholding.'),
                           'type': 'success', 'sticky': False}}
