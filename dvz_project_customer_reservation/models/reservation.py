from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.float_utils import float_compare


class DvzStockReservation(models.Model):
    _name = 'dvz.stock.reservation'
    _description = 'Project / Customer Stock Reservation'
    _order = 'id desc'
    _check_company_auto = True

    name = fields.Char(default='New', readonly=True, copy=False, required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    warehouse_id = fields.Many2one('stock.warehouse', required=True, check_company=True,
                                   domain="[('company_id', '=', company_id)]")
    project_id = fields.Many2one('project.project', string='Project', check_company=True)
    partner_id = fields.Many2one('res.partner', string='Customer')
    sale_order_id = fields.Many2one('sale.order', string='Related Sales Order', check_company=True)
    requested_by = fields.Many2one('res.users', default=lambda self: self.env.user, readonly=True)
    reservation_date = fields.Date(default=fields.Date.context_today)
    notes = fields.Text()
    line_ids = fields.One2many('dvz.stock.reservation.line', 'reservation_id', copy=True)
    state = fields.Selection([
        ('draft', 'Draft'), ('reserved', 'Reserved / Partially Reserved'),
        ('released', 'Released'),
    ], default='draft', readonly=True, copy=False, required=True)
    move_ids = fields.One2many('stock.move', 'dvz_reservation_id', string='Stock Reservation Moves', readonly=True)
    line_count = fields.Integer(compute='_compute_line_count')

    @api.depends('line_ids')
    def _compute_line_count(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)

    @api.onchange('sale_order_id')
    def _onchange_sale_order_id(self):
        if self.sale_order_id:
            self.partner_id = self.sale_order_id.partner_id

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = seq.next_by_code('dvz.stock.reservation') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        locked = {'company_id', 'warehouse_id', 'project_id', 'partner_id',
                  'sale_order_id', 'line_ids'}
        if locked.intersection(vals) and any(rec.state != 'draft' for rec in self):
            raise UserError(_('Release the current reservation and create a new request to change reserved details.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.state != 'draft' for rec in self):
            raise UserError(_('Only draft reservations can be deleted. Release confirmed reservations instead.'))
        return super().unlink()

    def action_reserve(self):
        StockMove = self.env['stock.move']
        customer_location = self.env.ref('stock.stock_location_customers')
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only draft requests can be reserved.'))
            if not rec.project_id and not rec.partner_id:
                raise UserError(_('Select a project or customer.'))
            if not rec.line_ids:
                raise UserError(_('Add at least one product line.'))
            src = rec.warehouse_id.lot_stock_id
            if not src or src.usage != 'internal':
                raise UserError(_('The selected warehouse has no valid stock location.'))
            new_moves = StockMove
            for line in rec.line_ids:
                if not line.product_id.is_storable:
                    raise UserError(_('Only storable products can be reserved: %s') % line.product_id.display_name)
                if float_compare(line.product_uom_qty, 0, precision_rounding=line.uom_id.rounding) <= 0:
                    raise UserError(_('Reserved quantity must be greater than zero.'))
                if line.product_id.company_id and line.product_id.company_id != rec.company_id:
                    raise UserError(_('Product belongs to a different company.'))
                vals = {
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.product_uom_qty,
                    'uom_id': line.uom_id.id,
                    'location_id': src.id,
                    'location_dest_id': customer_location.id,
                    'company_id': rec.company_id.id,
                    'dvz_reservation_id': rec.id,
                    'dvz_reservation_line_id': line.id,
                    'dvz_project_id': rec.project_id.id or False,
                    'dvz_customer_id': rec.partner_id.id or False,
                }
                new_moves |= StockMove.with_company(rec.company_id).create(vals)
            new_moves._action_confirm()
            new_moves._action_assign()
            rec.state = 'reserved'
        return True

    def action_retry_reserve(self):
        for rec in self:
            if rec.state != 'reserved':
                raise UserError(_('Only active requests can be retried.'))
            moves = rec.move_ids.filtered(lambda m: m.state in ('confirmed', 'partially_available'))
            if moves:
                moves._action_assign()
        return True

    def action_release(self):
        for rec in self:
            if rec.state != 'reserved':
                raise UserError(_('Only active reservations can be released.'))
            if any(move.state == 'done' for move in rec.move_ids):
                raise UserError(_('Completed stock movements cannot be released as reservations.'))
            rec.move_ids.filtered(lambda m: m.state != 'cancel')._action_cancel()
            rec.state = 'released'
        return True

    def action_view_moves(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Stock Moves'),
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('dvz_reservation_id', '=', self.id)],
            'context': {'create': False},
        }


class DvzStockReservationLine(models.Model):
    _name = 'dvz.stock.reservation.line'
    _description = 'Project / Customer Stock Reservation Line'
    _order = 'id'
    _check_company_auto = True

    reservation_id = fields.Many2one('dvz.stock.reservation', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='reservation_id.company_id', store=True, readonly=True)
    product_id = fields.Many2one('product.product', required=True,
                                 domain="[('is_storable', '=', True)]")
    uom_id = fields.Many2one('uom.uom', string='Unit', required=True,
                             default=lambda self: self.env.ref('uom.product_uom_unit'))
    product_uom_qty = fields.Float(string='Requested Qty', required=True, default=1,
                                   digits='Product Unit')
    move_id = fields.Many2one('stock.move', compute='_compute_move', string='Stock Move')
    reserved_qty = fields.Float(compute='_compute_reserved_qty', string='Actually Reserved', digits='Product Unit')
    remaining_qty = fields.Float(compute='_compute_reserved_qty', string='Still Needed', digits='Product Unit')

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.uom_id = self.product_id.uom_id

    @api.depends('reservation_id.move_ids', 'reservation_id.move_ids.state')
    def _compute_move(self):
        for line in self:
            line.move_id = line.reservation_id.move_ids.filtered(
                lambda m: m.dvz_reservation_line_id == line
            )[:1]

    @api.depends('move_id', 'move_id.state', 'move_id.quantity', 'product_uom_qty')
    def _compute_reserved_qty(self):
        for line in self:
            qty = 0.0
            if line.move_id and line.move_id.state in ('assigned', 'partially_available'):
                qty = line.move_id.uom_id._compute_quantity(line.move_id.quantity, line.uom_id)
            line.reserved_qty = qty
            line.remaining_qty = max(0.0, line.product_uom_qty - qty)

    @api.constrains('product_uom_qty')
    def _check_qty(self):
        for line in self:
            if line.product_uom_qty <= 0:
                raise ValidationError(_('Requested quantity must be positive.'))

    @api.constrains('uom_id', 'product_id')
    def _check_uom(self):
        for line in self:
            if line.product_id and line.uom_id.category_id != line.product_id.uom_id.category_id:
                raise ValidationError(_('The UoM must belong to the product UoM category.'))

    def write(self, vals):
        if any(rec.reservation_id.state != 'draft' for rec in self):
            raise UserError(_('Confirmed reservation lines cannot be edited.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.reservation_id.state != 'draft' for rec in self):
            raise UserError(_('Confirmed reservation lines cannot be deleted.'))
        return super().unlink()
