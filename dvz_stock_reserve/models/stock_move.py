from odoo import api, fields, models, _
from odoo.exceptions import UserError


class StockMove(models.Model):
    _inherit = 'stock.move'

    def action_dvz_assign_project(self):
        if not self:
            raise UserError(_('Select at least one stock move.'))
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only Inventory Managers can assign projects to historical stock reservations.'))
        if any(self.mapped('dvz_reserve_id')):
            raise UserError(_('Manual reservation moves already inherit their project. Select only standard Odoo moves.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Assign Project / Customer'),
            'res_model': 'dvz.reserve.move.assign',
            'view_mode': 'form',
            'target': 'new',
            'context': dict(self.env.context, default_move_ids=[(6, 0, self.ids)]),
        }

    # Prevent a partially released SO move from being automatically re-reserved
    # by the next scheduler / Check Availability action. Demand stays unchanged.
    dvz_release_hold = fields.Boolean(string='Reservation Release Hold', copy=False, default=False, index=True,
        help='Prevents automatic stock allocation on this move until re-enabled. Does not change Sales Order demand.')
    dvz_release_reference = fields.Char(string='Last Partial Release', copy=False, readonly=True)
    dvz_released_qty = fields.Float(string='Total Qty Released', digits='Product Unit', copy=False, readonly=True)
    dvz_release_date = fields.Datetime(string='Last Released On', readonly=True, copy=False)
    dvz_release_log_ids = fields.One2many('dvz.reserve.release.log', 'move_id', string='Release Audit')

    def _action_assign(self, force_qty=False):
        # Odoo 19 signature: preserve force_qty for Odoo's stock engine.
        # Suppress new allocations only for explicit released/held moves.
        permitted = self.filtered(lambda move: not move.dvz_release_hold)
        return super(StockMove, permitted)._action_assign(force_qty=force_qty) if permitted else None

    def action_dvz_partial_release(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only Inventory Managers may release reserved stock.'))
        moves = self.filtered(lambda m: m.state not in ('done','cancel') and m.location_id.usage == 'internal'
                              and m.quantity > 0 and not m.picked)
        if not moves or len(moves) != len(self):
            raise UserError(_('Only active, unpicked warehouse reservations can be partially released.'))
        # Persist the transient wizard *with its linked stock-move lines* before
        # opening the modal. Relying on default_get for an editable One2many
        # can cause the client to create a line without its required move_id.
        wizard = self.env['dvz.reserve.partial.release'].create({
            'move_ids': [fields.Command.set(moves.ids)],
            'line_ids': [fields.Command.create({
                'move_id': move.id,
                'release_qty': move.quantity,
            }) for move in moves],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Partial / Full Unreserve'),
            'res_model': 'dvz.reserve.partial.release',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
            'context': {'create': False},
        }

    def action_dvz_resume_reserve(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only Inventory Managers may resume reservation.'))
        for move in self:
            if move.state in ('done','cancel') or not move.dvz_release_hold:
                raise UserError(_('Select active moves with a reservation hold.'))
            if move.picked:
                raise UserError(_('Picked moves must be reviewed in Inventory.'))
            move.dvz_release_hold = False
            move._action_assign()
            if move.picking_id:
                move.picking_id.message_post(body=_('Reservation hold removed by %s; availability checked again.') % self.env.user.display_name)
        return True

    dvz_product_tracking = fields.Selection(related='product_id.tracking', string='Product Tracking', store=True, readonly=True)
    dvz_lot_names = fields.Char(string='Reserved Lot / Serial', compute='_compute_dvz_lot_names', search='_search_dvz_lot_names')

    @api.depends('move_line_ids.lot_id', 'move_line_ids.quantity')
    def _compute_dvz_lot_names(self):
        for move in self:
            move.dvz_lot_names = ', '.join(sorted(set(move.move_line_ids.mapped('lot_id.name'))))

    def _search_dvz_lot_names(self, operator, value):
        if operator not in ('=', '!=', 'like', 'ilike', '=like', '=ilike', 'not like', 'not ilike'):
            raise ValueError('Unsupported lot/serial search operator')
        negative = operator in ('!=', 'not like', 'not ilike')
        positive_op = {'!=': '=', 'not like': 'like', 'not ilike': 'ilike'}.get(operator, operator)
        lines = self.env['stock.move.line'].search([('lot_id.name', positive_op, value)])
        return [('id', 'not in' if negative else 'in', lines.mapped('move_id').ids)]

    dvz_reserve_id = fields.Many2one('dvz.reserve',
                                          string='Aala Manual Reservation',
                                          readonly=True, copy=False, index=True, ondelete='restrict')
    dvz_reserve_line_id = fields.Many2one('dvz.reserve.line',
                                               string='Aala Reservation Line',
                                               readonly=True, copy=False, index=True, ondelete='restrict')
    dvz_project_id = fields.Many2one('project.project', string='Reserved For Project',
                                      readonly=True, copy=False, index=True)
    dvz_customer_id = fields.Many2one('res.partner', string='Reserved For Customer',
                                       readonly=True, copy=False, index=True)
    dvz_report_customer_id = fields.Many2one('res.partner', string='Customer (Reporting)',
                                             compute='_compute_dvz_report_customer', store=True, index=True)

    @api.depends('dvz_customer_id', 'partner_id', 'picking_id.partner_id')
    def _compute_dvz_report_customer(self):
        for move in self:
            move.dvz_report_customer_id = (move.dvz_customer_id or move.picking_id.partner_id or move.partner_id)

    dvz_reservation_gap = fields.Float(
        string='Unreserved Quantity', compute='_compute_dvz_reservation_gap',
        store=True, digits='Product Unit',
        help='Demand not yet assigned to this move. This is not a physical stock count.')
    dvz_reservation_kind = fields.Selection(
        [('manual', 'Manual'), ('standard', 'Standard Odoo')],
        string='Reservation Type', compute='_compute_dvz_reservation_kind',
        store=True, index=True)

    @api.depends('product_uom_qty', 'quantity')
    def _compute_dvz_reservation_gap(self):
        for move in self:
            move.dvz_reservation_gap = max(0.0, move.product_uom_qty - move.quantity)

    @api.depends('dvz_reserve_id')
    def _compute_dvz_reservation_kind(self):
        for move in self:
            move.dvz_reservation_kind = 'manual' if move.dvz_reserve_id else 'standard'


    dvz_current_reserved_qty = fields.Float(
        string='Currently Reserved', compute='_compute_dvz_current_reserved_qty',
        store=True, digits='Product Unit',
        help='Actual stock allocation for an open move; completed deliveries are not still reserved.')
    dvz_delivered_qty = fields.Float(
        string='Delivered Qty', compute='_compute_dvz_current_reserved_qty',
        store=True, digits='Product Unit',
        help='Quantity completed on a delivered stock move.')

    @api.depends('state', 'quantity')
    def _compute_dvz_current_reserved_qty(self):
        for move in self:
            move.dvz_delivered_qty = move.quantity if move.state == 'done' else 0.0
            move.dvz_current_reserved_qty = (
                move.quantity if move.state in ('assigned', 'partially_available') else 0.0
            )

    dvz_report_status = fields.Selection(
        [('full', 'Fully Reserved'), ('partial', 'Partially Reserved'),
         ('short', 'Not Reserved'), ('held', 'Released / On Hold'),
         ('delivered', 'Delivered / Stock Deducted'), ('other', 'Other')],
        string='Reservation Status', compute='_compute_dvz_report_status',
        store=True, index=True,
        help='Visual status of the stock move based on reserved quantity and demand.')

    @api.depends('state', 'product_uom_qty', 'quantity', 'dvz_release_hold')
    def _compute_dvz_report_status(self):
        for move in self:
            if move.state == 'done':
                move.dvz_report_status = 'delivered'
            elif move.dvz_release_hold and move.quantity <= 0:
                move.dvz_report_status = 'held'
            elif move.state == 'assigned' and move.quantity >= move.product_uom_qty - 0.000001:
                move.dvz_report_status = 'full'
            elif move.quantity > 0 and move.quantity < move.product_uom_qty - 0.000001:
                move.dvz_report_status = 'partial'
            elif move.quantity <= 0 and move.product_uom_qty > 0:
                move.dvz_report_status = 'short'
            elif move.state == 'partially_available':
                move.dvz_report_status = 'partial'
            else:
                move.dvz_report_status = 'other'
