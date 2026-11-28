from odoo import fields, models, _
from odoo.exceptions import UserError


class ReleaseMarker(models.Model):
    _name = 'dvz.sale.lock.release.marker'
    _description = 'Explicit sales order reservation release'
    order_id = fields.Many2one('sale.order', required=True, ondelete='cascade', index=True)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_dvz_close(self):
        self._dvz_require_lock_group()
        self._dvz_lock_rows()
        if any(order.state != 'sale' for order in self):
            raise UserError(_('Only confirmed Sales Orders can be closed.'))
        moves = self.env['stock.move'].sudo().search([
            ('sale_line_id.order_id', 'in', self.ids),
            ('state', 'not in', ['done', 'cancel']),
            ('location_dest_id.usage', '=', 'customer'),
        ])
        if any(moves.mapped('picked')) or any(moves.move_line_ids.mapped('picked')):
            raise UserError(_('Complete or unpick the open delivery before closing.'))
        markers = self.env['dvz.sale.lock.release.marker'].sudo()
        existing = markers.search([('order_id', 'in', self.ids)]).mapped('order_id')
        markers.create([{'order_id': order.id} for order in self if order.id not in existing.ids])
        moves._do_unreserve()
        return super().action_dvz_close()

    def write(self, vals):
        result = super().write(vals)
        if 'locked' in vals and not vals['locked']:
            self.env['dvz.sale.lock.release.marker'].sudo().search([
                ('order_id', 'in', self.ids),
            ]).unlink()
        return result


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_assign(self, *args, **kwargs):
        candidates = self.filtered(lambda m: m.location_dest_id.usage == 'customer' and m.sale_line_id)
        orders = candidates.sudo().mapped('sale_line_id.order_id')
        blocked = set(self.env['dvz.sale.lock.release.marker'].sudo().search([
            ('order_id', 'in', orders.ids),
            ('order_id.locked', '=', True),
        ]).mapped('order_id').ids)
        allowed = self - candidates.filtered(lambda m: m.sudo().sale_line_id.order_id.id in blocked)
        if allowed:
            return super(StockMove, allowed)._action_assign(*args, **kwargs)
