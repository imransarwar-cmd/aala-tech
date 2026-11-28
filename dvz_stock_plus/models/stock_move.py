from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import is_enabled


class StockMove(models.Model):
    _inherit = 'stock.move'

    dvz_plus_so_id = fields.Many2one('sale.order', string='Source Sales Order',
        compute='_compute_dvz_plus_so', store=True, index=True)
    dvz_plus_shortage_qty = fields.Float(string='Open Shortage', compute='_compute_dvz_plus_shortage', digits='Product Unit')
    dvz_plus_stock_on_hand = fields.Float(string='Warehouse On Hand',
        compute='_compute_dvz_plus_availability', digits='Product Unit')
    dvz_plus_stock_free = fields.Float(string='Warehouse Free',
        compute='_compute_dvz_plus_availability', digits='Product Unit')
    dvz_plus_stock_reserved = fields.Float(string='Warehouse Reserved',
        compute='_compute_dvz_plus_availability', digits='Product Unit')
    dvz_plus_last_synced = fields.Datetime(string='Audit Last Checked', readonly=True)
    dvz_plus_snapshot_id = fields.One2many('dvz.plus.snapshot', 'move_id', string='Allocation Snapshot')

    @api.depends('sale_line_id', 'sale_line_id.order_id')
    def _compute_dvz_plus_so(self):
        for move in self:
            move.dvz_plus_so_id = move.sale_line_id.order_id if move.sale_line_id else False

    @api.depends('product_uom_qty', 'quantity', 'state')
    def _compute_dvz_plus_shortage(self):
        for move in self:
            move.dvz_plus_shortage_qty = (max(0.0, move.product_uom_qty - move.quantity)
                if move.state not in ('done', 'cancel') else 0.0)

    @api.depends('product_id', 'location_id', 'company_id')
    def _compute_dvz_plus_availability(self):
        enabled = is_enabled(self.env, 'availability', True)
        for move in self:
            move.dvz_plus_stock_on_hand = 0.0
            move.dvz_plus_stock_free = 0.0
            move.dvz_plus_stock_reserved = 0.0
            if not enabled or not move.product_id or not move.location_id:
                continue
            if move.location_id.usage != 'internal':
                continue
            product = move.product_id.with_company(move.company_id).with_context(location=move.location_id.id)
            move.dvz_plus_stock_on_hand = product.qty_available
            move.dvz_plus_stock_free = product.free_qty
            move.dvz_plus_stock_reserved = max(0.0, product.qty_available - product.free_qty)

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        if is_enabled(self.env, 'auto_project', True):
            moves._dvz_plus_link_projects()
        return moves

    def _dvz_plus_project_for_order(self, order):
        # Only exact, unambiguous links; never guess from customer or SO name.
        if ('project_id' in order._fields and
                order._fields['project_id'].comodel_name == 'project.project' and
                order.project_id):
            return order.project_id
        projects = self.env['project.project']
        if 'sale_order_id' in projects._fields:
            found = projects.search([('sale_order_id', '=', order.id)], limit=2)
            if len(found) == 1:
                return found
        if 'sale_order_ids' in projects._fields:
            found = projects.search([('sale_order_ids', 'in', [order.id])], limit=2)
            if len(found) == 1:
                return found
        return projects

    def _dvz_plus_link_projects(self):
        if not is_enabled(self.env, 'auto_project', True):
            return 0
        count = 0
        for move in self:
            if move.dvz_reserve_id or move.dvz_project_id or not move.sale_line_id:
                continue
            order = move.sale_line_id.order_id
            project = move._dvz_plus_project_for_order(order)
            if project and (not project.company_id or project.company_id == move.company_id):
                move.write({'dvz_project_id': project.id})
                count += 1
        return count

    def action_dvz_plus_bulk_review(self):
        if not is_enabled(self.env, 'bulk', True):
            raise UserError(_('Bulk allocation actions are disabled in Inventory settings.'))
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Inventory Manager rights are required.'))
        if not self:
            raise UserError(_('Select one or more stock moves.'))
        linked = self._dvz_plus_link_projects()
        if is_enabled(self.env, 'audit', True):
            self.env['dvz.plus.snapshot'].sudo().sync_moves(self)
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': _('Allocation Review'),
                       'message': _('%s moves reviewed; %s projects auto-linked.') % (len(self), linked),
                       'type': 'success', 'sticky': False}}
