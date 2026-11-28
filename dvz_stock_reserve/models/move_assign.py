from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class DvzReserveMoveAssign(models.TransientModel):
    _name = 'dvz.reserve.move.assign'
    _description = 'Assign Project to Standard Stock Reservations'

    move_ids = fields.Many2many('stock.move', string='Selected Stock Moves', readonly=True)
    move_count = fields.Integer(compute='_compute_move_count')
    project_id = fields.Many2one('project.project', string='Project', required=True)
    update_customer = fields.Boolean(string='Also Set Reporting Customer', default=False)
    customer_id = fields.Many2one('res.partner', string='Customer')
    reason = fields.Char(string='Assignment Reference / Reason', required=True)

    @api.depends('move_ids')
    def _compute_move_count(self):
        for rec in self:
            rec.move_count = len(rec.move_ids)

    @api.constrains('update_customer', 'customer_id')
    def _check_customer(self):
        for rec in self:
            if rec.update_customer and not rec.customer_id:
                raise ValidationError(_('Select a customer when enabling customer update.'))

    def action_apply(self):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only Inventory Managers may assign reporting projects.'))
        moves = self.move_ids.exists()
        if not moves:
            raise UserError(_('No stock moves selected.'))
        if any(moves.mapped('dvz_reserve_id')):
            raise UserError(_('Manual reservations must be edited on their reservation documents.'))
        if any(move.company_id and self.project_id.company_id and
               move.company_id != self.project_id.company_id for move in moves):
            raise UserError(_('Project company must match the selected stock moves.'))
        for move in moves:
            previous = move.dvz_project_id.display_name or '-'
            vals = {'dvz_project_id': self.project_id.id}
            if self.update_customer:
                vals['dvz_customer_id'] = self.customer_id.id
            move.write(vals)
            if move.picking_id:
                move.picking_id.message_post(body=_(
                    'Stock reservation reporting: product %(product)s, '
                    'project %(before)s -> %(after)s; customer updated: %(customer)s; '
                    'reason/reference: %(reason)s; by %(user)s.'
                ) % {
                    'product': move.product_id.display_name,
                    'before': previous,
                    'after': self.project_id.display_name,
                    'customer': self.customer_id.display_name if self.update_customer else _('No'),
                    'reason': self.reason,
                    'user': self.env.user.display_name,
                })
        return {'type': 'ir.actions.client', 'tag': 'reload'}
