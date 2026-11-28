from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import is_enabled


class DvzPlusDashboard(models.TransientModel):
    _name = 'dvz.plus.dashboard'
    _description = 'Stock Allocation Overview (live)'

    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    move_count = fields.Integer(compute='_compute_metrics')
    demand_qty = fields.Float(compute='_compute_metrics', digits='Product Unit')
    reserved_qty = fields.Float(compute='_compute_metrics', digits='Product Unit')
    delivered_qty = fields.Float(compute='_compute_metrics', digits='Product Unit')
    short_qty = fields.Float(compute='_compute_metrics', digits='Product Unit')
    manual_count = fields.Integer(compute='_compute_metrics')
    standard_count = fields.Integer(compute='_compute_metrics')

    @api.depends('company_id')
    def _compute_metrics(self):
        for rec in self:
            # Aggregate raw quantities across products is operational only;
            # UoMs may differ, so totals must not be treated as comparable units.
            moves = self.env['stock.move'].search([
                ('company_id', '=', rec.company_id.id),
                ('state', '!=', 'cancel'), ('product_uom_qty', '>', 0),
                '|', ('picking_type_id.code', 'in', ['outgoing', 'internal']),
                ('dvz_reserve_id', '!=', False),
            ])
            rec.move_count = len(moves)
            rec.demand_qty = sum(moves.mapped('product_uom_qty'))
            rec.reserved_qty = sum(moves.mapped('dvz_current_reserved_qty'))
            rec.delivered_qty = sum(moves.mapped('dvz_delivered_qty'))
            rec.short_qty = sum(max(0.0, m.product_uom_qty - m.quantity)
                                for m in moves if m.state != 'done')
            rec.manual_count = len(moves.filtered('dvz_reserve_id'))
            rec.standard_count = rec.move_count - rec.manual_count

    @api.model
    def action_open(self):
        if not is_enabled(self.env, 'dashboard', True):
            raise UserError(_('The allocation dashboard is disabled in Inventory settings.'))
        rec = self.create({'company_id': self.env.company.id})
        return {'type': 'ir.actions.act_window', 'res_model': self._name,
                'view_mode': 'form', 'res_id': rec.id, 'target': 'current',
                'name': _('Stock Allocation Overview')}

    def action_register(self):
        self.ensure_one()
        action = self.env.ref('dvz_stock_reserve.action_dvz_reserved_moves').read()[0]
        action['domain'] = [('company_id', '=', self.company_id.id),
            ('state', '!=', 'cancel'), ('product_uom_qty', '>', 0),
            '|', ('picking_type_id.code', 'in', ['outgoing', 'internal']),
            ('dvz_reserve_id', '!=', False)]
        return action
