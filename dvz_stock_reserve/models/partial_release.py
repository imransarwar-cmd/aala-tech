from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_is_zero


class DvzReserveReleaseLog(models.Model):
    _name = 'dvz.reserve.release.log'
    _description = 'Stock Reservation Release Audit'
    _order = 'id desc'

    name = fields.Char(string='Release Reference', required=True, readonly=True, index=True)
    move_id = fields.Many2one('stock.move', required=True, readonly=True, ondelete='restrict', index=True)
    reservation_id = fields.Many2one('dvz.reserve', readonly=True, ondelete='restrict')
    picking_id = fields.Many2one('stock.picking', readonly=True)
    project_id = fields.Many2one('project.project', readonly=True)
    customer_id = fields.Many2one('res.partner', readonly=True)
    product_id = fields.Many2one('product.product', readonly=True)
    quantity = fields.Float(string='Released Quantity', digits='Product Unit', readonly=True)
    quantity_before = fields.Float(string='Reserved Before', digits='Product Unit', readonly=True)
    quantity_after = fields.Float(string='Reserved After', digits='Product Unit', readonly=True)
    release_date = fields.Datetime(default=fields.Datetime.now, readonly=True)
    user_id = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)
    reason = fields.Char(string='Release Reason / Ticket', readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)


class DvzReservePartialRelease(models.TransientModel):
    _name = 'dvz.reserve.partial.release'
    _description = 'Partial Release of Reserved Stock'

    move_ids = fields.Many2many('stock.move', string='Selected Stock Moves', readonly=True)
    line_ids = fields.One2many('dvz.reserve.partial.release.line', 'wizard_id', string='Release Quantities')
    reason = fields.Char(string='Reason / Approval Reference', required=True)
    confirm_stock_is_not_delivered = fields.Boolean(
        string='I confirm these quantities are not delivered or physically picked', required=True)

    # Wizard and its One2many rows are created together by
    # stock.move.action_dvz_partial_release; no client-generated default rows.

    def action_release(self):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only Inventory Managers may release reserved stock.'))
        if not self.confirm_stock_is_not_delivered:
            raise UserError(_('Confirm the stock is not delivered or physically picked.'))
        if not self.reason or not self.reason.strip():
            raise UserError(_('Enter a release reason or approval reference.'))
        if not self.line_ids:
            raise UserError(_('No lines selected.'))
        if len(self.line_ids) != len(self.line_ids.mapped('move_id')):
            raise UserError(_('A stock move was selected more than once.'))
        if set(self.line_ids.mapped('move_id').ids) != set(self.move_ids.ids):
            raise UserError(_('Selected moves do not match release lines.'))

        for line in self.line_ids:
            move = line.move_id.exists()
            if not move or move.state not in ('assigned', 'partially_available'):
                raise UserError(_('Stock move is no longer reserved. Reload and try again.'))
            if move.picked or move.state in ('done','cancel') or move.picking_id.state == 'done':
                raise UserError(_('Picked/delivered stock cannot be unreserved. Use a real Inventory Return.'))
            if move.location_id.usage != 'internal' or not move.product_id.is_storable:
                raise UserError(_('Only warehouse stock moves for storable products are supported.'))
            rounding = move.product_uom.rounding
            qty = line.release_qty
            original = move.quantity
            if float_compare(qty, 0, precision_rounding=rounding) <= 0:
                raise UserError(_('Release quantity must be positive for %s.') % move.product_id.display_name)
            if float_compare(qty, original, precision_rounding=rounding) > 0:
                raise UserError(_('Release quantity exceeds reserved quantity for %s.') % move.product_id.display_name)
            if float_compare(move.product_uom.round(qty), qty, precision_rounding=rounding) != 0:
                raise UserError(_('Release quantity must match the UoM precision for %s.') % move.product_id.display_name)
            if move.product_id.tracking == 'serial' and float_compare(qty, round(qty), precision_rounding=rounding):
                raise UserError(_('Serial-numbered quantities must be whole units.'))
            if any(ml.picked for ml in move.move_line_ids):
                raise UserError(_('Picked stock move lines must be released through Inventory.'))

            # Stop Odoo schedulers from re-assigning the freed stock.
            # Odoo 19 stock.move.line.write adjusts the corresponding reserved quants.
            move.dvz_release_hold = True
            remaining = qty
            for ml in move.move_line_ids.sorted('id', reverse=True):
                if float_is_zero(remaining, precision_rounding=rounding):
                    break
                ml_reserved = ml.product_uom_id._compute_quantity(ml.quantity, move.product_uom)
                if ml_reserved <= 0:
                    continue
                take = min(ml_reserved, remaining)
                new_quantity = ml.quantity - move.product_uom._compute_quantity(take, ml.product_uom_id)
                # Odoo core ORM synchronizes stock.quant reserved_quantity here.
                ml.write({'quantity': max(0.0, new_quantity)})
                remaining -= take
            if not float_is_zero(remaining, precision_rounding=rounding):
                raise UserError(_('Stock move line quantities do not match reservation for %s.') % move.product_id.display_name)
            move.invalidate_recordset(['quantity', 'state'])
            after = move.quantity
            if float_compare(original - after, qty, precision_rounding=rounding) != 0:
                raise UserError(_('Released quantity differs from request for %s. No changes were committed.') % move.product_id.display_name)
            ref = self.env['ir.sequence'].next_by_code('dvz.reserve.partial.release')
            if not ref:
                raise UserError(_('Missing partial release sequence; upgrade DVZ Stock Reserve.'))
            move.write({
                'dvz_release_reference': ref,
                'dvz_released_qty': move.dvz_released_qty + qty,
                'dvz_release_date': fields.Datetime.now(),
            })
            self.env['dvz.reserve.release.log'].create({
                'name': ref, 'move_id': move.id,
                'reservation_id': move.dvz_reserve_id.id,
                'picking_id': move.picking_id.id,
                'project_id': move.dvz_project_id.id,
                'customer_id': move.dvz_report_customer_id.id,
                'product_id': move.product_id.id,
                'quantity': qty, 'quantity_before': original, 'quantity_after': after,
                'reason': self.reason, 'company_id': move.company_id.id,
            })
            message = _('Stock reservation released: %s; product: %s; quantity: %s; remaining reserved: %s; reason: %s. Re-reservation is on hold.') % (
                ref, move.product_id.display_name, qty, after, self.reason)
            if move.picking_id:
                move.picking_id.message_post(body=message)
            if move.dvz_reserve_id:
                move.dvz_reserve_id.message_post(body=message)
        return {'type':'ir.actions.act_window', 'res_model':'stock.move', 'view_mode':'list',
                'name':_('All Reserved Stock'), 'target':'current',
                'domain':[('id','in',self.move_ids.ids)]}


class DvzReservePartialReleaseLine(models.TransientModel):
    _name = 'dvz.reserve.partial.release.line'
    _description = 'Partial Release Quantity Line'

    wizard_id = fields.Many2one('dvz.reserve.partial.release', required=True, ondelete='cascade')
    move_id = fields.Many2one('stock.move', string='Stock Move', required=True, readonly=True)
    product_id = fields.Many2one('product.product', related='move_id.product_id', readonly=True)
    project_id = fields.Many2one('project.project', related='move_id.dvz_project_id', readonly=True)
    customer_id = fields.Many2one('res.partner', related='move_id.dvz_report_customer_id', readonly=True)
    reserved_qty = fields.Float(related='move_id.quantity', string='Reserved Now', readonly=True)
    release_qty = fields.Float(string='Release Qty', digits='Product Unit', required=True)
    uom_id = fields.Many2one('uom.uom', related='move_id.product_uom', readonly=True)
