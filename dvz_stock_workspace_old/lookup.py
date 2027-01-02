from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ReserveLookup(models.Model):
    _inherit = 'dvz.reserve'

    dvz_workspace_so_id = fields.Many2one(
        'sale.order', string='SO Number', copy=False, tracking=True, ondelete='restrict')
    dvz_workspace_account_id = fields.Many2one(
        'account.analytic.account', string='Project / Analytic Account',
        copy=False, tracking=True, ondelete='restrict')
    dvz_lookup_code = fields.Char(string='Analytic Code', store=False, copy=False,
                                  help='Enter a complete code and press Tab to find its account.')

    def _dvz_order_account(self):
        order = self.dvz_workspace_so_id
        if order:
            for key in ('analytic_account_id', 'analytic_id'):
                field = order._fields.get(key)
                if (field and field.type == 'many2one' and
                        field.comodel_name == 'account.analytic.account' and order[key]):
                    return order[key]
            project = self._dvz_order_project()
            if project and project.account_id:
                return project.account_id
            ids = {int(key) for line in order.order_line if not line.display_type
                   for keys, percentage in (line.analytic_distribution or {}).items() if percentage
                   for key in keys.split(',') if key.isdecimal()}
            if len(ids) == 1:
                return self.env['account.analytic.account'].search([
                    ('company_id', 'in', [False, self.company_id.id]), ('id', 'in', list(ids))])
        return self.env['account.analytic.account'].browse()

    def _dvz_order_project(self):
        order = self.dvz_workspace_so_id
        for key in ('project_id', 'project_ids'):
            field = order._fields.get(key)
            if (order and field and getattr(field, 'comodel_name', None) == 'project.project'
                    and len(order[key]) == 1):
                return order[key]
        return self.env['project.project'].browse()

    @api.onchange('dvz_workspace_so_id')
    def _dvz_lookup_order(self):
        order = self.dvz_workspace_so_id
        self.partner_id = order.partner_id if order else False
        self.sale_reference = order.name if order else False
        self.project_id = self._dvz_order_project() if order else False
        self.dvz_workspace_account_id = self._dvz_order_account() if order else False
        return self._dvz_lookup_account()

    @api.onchange('dvz_lookup_code')
    def _dvz_lookup_by_code(self):
        code = (self.dvz_lookup_code or '').strip()
        if not code:
            return
        self.dvz_lookup_code = False
        accounts = self.env['account.analytic.account'].search([
            ('company_id', 'in', [False, self.company_id.id]), ('code', '=', code)], limit=2)
        if len(accounts) != 1:
            self.dvz_workspace_account_id = False
            self.project_id = False
            message = (_('Several accounts have this code. Select the correct account by name.')
                       if accounts else _('No matching account. Check the code or search by name.'))
            return {'warning': {'title': _('Analytic Code'), 'message': message}}
        self.dvz_workspace_account_id = accounts
        return self._dvz_lookup_account()

    @api.onchange('dvz_workspace_account_id')
    def _dvz_lookup_account(self):
        account = self.dvz_workspace_account_id
        if not account:
            if self.project_id and self.project_id.account_id:
                self.project_id = False
            return
        if self.project_id and self.project_id.account_id == account:
            return
        projects = self.env['project.project'].search([
            ('account_id', '=', account.id),
            ('company_id', 'in', [False, self.company_id.id])], limit=2)
        self.project_id = projects if len(projects) == 1 else False
        if len(projects) > 1:
            return {'warning': {'title': _('Select project'),
                                'message': _('Several projects share this account. Only the analytic account will be saved. A customer is required.')}}

    @api.onchange('project_id')
    def _dvz_project_account(self):
        if self.project_id:
            self.dvz_workspace_account_id = self.project_id.account_id

    @api.constrains('dvz_workspace_so_id', 'dvz_workspace_account_id', 'partner_id',
                    'company_id', 'project_id', 'state')
    def _dvz_check_lookup(self):
        for rec in self:
            order = rec.dvz_workspace_so_id
            account = rec.dvz_workspace_account_id
            if not (order or account) or rec.state == 'cancel':
                continue
            if order:
                if order.company_id != rec.company_id or order.state != 'sale':
                    raise ValidationError(_('Choose a confirmed sales order in this company.'))
                if order.partner_id != rec.partner_id:
                    raise ValidationError(_('Customer must match the sales order. Select the order again.'))
                expected = rec._dvz_order_account()
                if expected and expected != account:
                    raise ValidationError(_('Select the analytic account linked to the sales order.'))
            if account and account.company_id and account.company_id != rec.company_id:
                raise ValidationError(_('Choose an analytic account in this company.'))
            if rec.project_id and (rec.project_id.account_id != account or
                                   (rec.project_id.company_id and rec.project_id.company_id != rec.company_id)):
                raise ValidationError(_('Choose a project matching this company and analytic account.'))

    def write(self, vals):
        if {'dvz_workspace_so_id', 'dvz_workspace_account_id'}.intersection(vals):
            if any(rec.state != 'draft' for rec in self):
                raise ValidationError(_('Only draft reservations can change order or analytic account.'))
        return super().write(vals)
