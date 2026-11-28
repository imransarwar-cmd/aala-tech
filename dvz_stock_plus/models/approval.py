from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import is_enabled


class DvzPlusApproval(models.Model):
    _name = 'dvz.plus.approval'
    _description = 'DVZ Stock Partial Release Approval'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(default='New', readonly=True, copy=False)
    state = fields.Selection([('pending', 'Pending Approval'), ('approved', 'Approved'),
                              ('executed', 'Released'), ('rejected', 'Rejected')],
                             default='pending', tracking=True, required=True)
    requested_by = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)
    approved_by = fields.Many2one('res.users', readonly=True)
    reason = fields.Char(required=True, readonly=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, readonly=True)
    confirmed = fields.Boolean(readonly=True)
    line_ids = fields.One2many('dvz.plus.approval.line', 'approval_id', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dvz.plus.approval') or 'New'
        return super().create(vals_list)

    def action_approve(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only Inventory Managers may approve stock release.'))
        for rec in self:
            if rec.state != 'pending':
                raise UserError(_('Only pending requests can be approved.'))
            if rec.requested_by == self.env.user:
                raise UserError(_('A different Inventory Manager must approve this request.'))
            rec.write({'state': 'approved', 'approved_by': self.env.user.id})
        return True

    def action_reject(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only Inventory Managers may reject requests.'))
        for rec in self:
            if rec.state != 'pending':
                raise UserError(_('Only pending requests can be rejected.'))
            rec.state = 'rejected'
        return True

    def action_execute(self):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Inventory Manager access required.'))
        if self.state != 'approved':
            raise UserError(_('This release must be approved first.'))
        if not self.line_ids:
            raise UserError(_('The approval request has no stock moves.'))
        move_ids = self.line_ids.mapped('move_id').ids
        wizard = self.env['dvz.reserve.partial.release'].create({
            'move_ids': [fields.Command.set(move_ids)],
            'reason': self.reason,
            'confirm_stock_is_not_delivered': self.confirmed,
            'line_ids': [fields.Command.create({
                'move_id': line.move_id.id, 'release_qty': line.quantity,
            }) for line in self.line_ids],
        })
        wizard.with_context(dvz_plus_approved_release_id=self.id).action_release()
        self.state = 'executed'
        if is_enabled(self.env, 'audit', True):
            self.env['dvz.plus.snapshot'].sync_moves(self.line_ids.mapped('move_id'))
        return True


class DvzPlusApprovalLine(models.Model):
    _name = 'dvz.plus.approval.line'
    _description = 'DVZ Partial Release Approval Line'

    approval_id = fields.Many2one('dvz.plus.approval', required=True, ondelete='cascade')
    move_id = fields.Many2one('stock.move', required=True, readonly=True, ondelete='restrict')
    product_id = fields.Many2one('product.product', related='move_id.product_id', readonly=True)
    quantity = fields.Float(required=True, digits='Product Unit', readonly=True)


class DvzReservePartialRelease(models.TransientModel):
    _inherit = 'dvz.reserve.partial.release'

    def action_release(self):
        if not is_enabled(self.env, 'approval', False):
            return super().action_release()
        approved_id = self.env.context.get('dvz_plus_approved_release_id')
        if approved_id:
            request = self.env['dvz.plus.approval'].browse(approved_id).exists()
            if (not request or request.state != 'approved' or
                    not self.env.user.has_group('stock.group_stock_manager') or
                    set(self.move_ids.ids) != set(request.line_ids.mapped('move_id').ids) or
                    any(len(request.line_ids.filtered(
                        lambda row: row.move_id == line.move_id)) != 1 or
                        abs(line.release_qty - request.line_ids.filtered(
                            lambda row: row.move_id == line.move_id).quantity) > 0.000001
                        for line in self.line_ids)):
                raise UserError(_('Invalid approved release request.'))
            return super().action_release()
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Inventory Manager access required.'))
        if not self.confirm_stock_is_not_delivered or not self.reason or not self.line_ids:
            raise UserError(_('Complete all required release details.'))
        if len(set(self.move_ids.mapped('company_id').ids)) != 1:
            raise UserError(_('Select stock moves from one company per approval.'))
        request = self.env['dvz.plus.approval'].create({
            'company_id': self.move_ids.company_id.id,
            'reason': self.reason, 'confirmed': self.confirm_stock_is_not_delivered,
            'line_ids': [fields.Command.create({
                'move_id': line.move_id.id, 'quantity': line.release_qty,
            }) for line in self.line_ids],
        })
        return {'type': 'ir.actions.act_window', 'name': _('Release Approval'),
                'res_model': 'dvz.plus.approval', 'res_id': request.id,
                'view_mode': 'form', 'target': 'current'}
