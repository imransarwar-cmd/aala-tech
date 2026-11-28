from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare


class AalaStockReservation(models.Model):
    _name = 'aala.stock.reservation'
    _description = 'Project and Customer Stock Reservation'
    _order = 'id desc'

    name = fields.Char(default='New', readonly=True, copy=False, required=True)
    partner_id = fields.Many2one('res.partner', string='Customer', tracking=False)
    project_id = fields.Many2one('project.project', string='Project')
    warehouse_id = fields.Many2one('stock.warehouse', required=True, check_company=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    sale_reference = fields.Char(string='SO / Reference (Optional)')
    note = fields.Text()
    line_ids = fields.One2many('aala.stock.reservation.line', 'reservation_id', string='Products', copy=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('reserved', 'Reserved / Partially Reserved'),
        ('cancel', 'Released'),
    ], default='draft', required=True, readonly=True, copy=False)
    requested_qty = fields.Float(compute='_compute_totals', string='Requested Qty')
    reserved_qty = fields.Float(compute='_compute_totals', string='Reserved Qty')
    move_ids = fields.One2many('stock.move', 'aala_reservation_id', string='Stock Moves', readonly=True)

    @api.depends('line_ids.quantity', 'line_ids.reserved_qty')
    def _compute_totals(self):
        for record in self:
            record.requested_qty = sum(record.line_ids.mapped('quantity'))
            record.reserved_qty = sum(record.line_ids.mapped('reserved_qty'))

    @api.constrains('partner_id', 'project_id')
    def _check_target(self):
        for record in self:
            if not record.partner_id and not record.project_id:
                raise ValidationError(_('Select a customer, a project, or both.'))

    @api.constrains('warehouse_id', 'company_id')
    def _check_company_warehouse(self):
        for record in self:
            if record.warehouse_id.company_id != record.company_id:
                raise ValidationError(_('The warehouse must belong to the selected company.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('aala.stock.reservation') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        protected = {'partner_id', 'project_id', 'warehouse_id', 'company_id', 'line_ids'}
        if protected.intersection(vals) and any(rec.state != 'draft' for rec in self):
            raise UserError(_('You cannot change the reservation details after confirmation. Release it and create a new reservation.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.state != 'draft' for rec in self):
            raise UserError(_('Confirmed or released reservations cannot be deleted. They are retained for audit purposes.'))
        return super().unlink()

    def action_reserve(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only draft reservations can be confirmed.'))
            if not rec.line_ids:
                raise UserError(_('Add at least one product line.'))
            src = rec.warehouse_id.lot_stock_id
            dest = self.env.ref('stock.stock_location_customers')
            if not src or not dest:
                raise UserError(_('Warehouse stock location or Customers virtual location is missing.'))
            # Create demand only; NEVER validate / deliver. Stock moves reserve available quants.
            created_moves = self.env['stock.move']
            for line in rec.line_ids:
                product = line.product_id
                if not product.is_storable:
                    raise UserError(_('Only storable products can be reserved: %s') % product.display_name)
                move = self.env['stock.move'].with_company(rec.company_id).create({
                    'name': '%s - %s' % (rec.name, product.display_name),
                    'origin': rec.name,
                    'company_id': rec.company_id.id,
                    'product_id': product.id,
                    'product_uom_qty': line.quantity,
                    'uom_id': product.uom_id.id,
                    'location_id': src.id,
                    'location_dest_id': dest.id,
                    'picking_type_id': rec.warehouse_id.out_type_id.id,
                    'procure_method': 'make_to_stock',
                    'aala_reservation_id': rec.id,
                    'aala_reservation_line_id': line.id,
                    'aala_project_id': rec.project_id.id,
                    'aala_customer_id': rec.partner_id.id,
                })
                created_moves |= move
            created_moves._action_confirm(merge=False)
            # Do not use any direct stock.move.line writes. Core handles quant reservations.
            created_moves._action_assign()
            rec.state = 'reserved'
        return True

    def action_retry(self):
        for rec in self:
            if rec.state != 'reserved':
                raise UserError(_('Only confirmed reservations can be reassigned.'))
            moves = rec.move_ids.filtered(lambda m: m.state in ('confirmed', 'waiting', 'partially_available'))
            if moves:
                moves._action_assign()
        return True

    def action_release(self):
        for rec in self:
            if rec.state != 'reserved':
                raise UserError(_('Only active reservations can be released.'))
            moves = rec.move_ids
            if any(m.state == 'done' for m in moves):
                raise UserError(_('Some reservation moves are already done. Review them in Inventory before releasing.'))
            # Odoo _action_cancel releases reserved quants through stock core. NO unlink.
            active = moves.filtered(lambda m: m.state != 'cancel')
            if active:
                active._action_cancel()
            rec.state = 'cancel'
        return True

    def action_view_moves(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reservation Stock Moves'),
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('aala_reservation_id', '=', self.id)],
            'context': {'create': False, 'edit': False, 'delete': False},
        }


class AalaStockReservationLine(models.Model):
    _name = 'aala.stock.reservation.line'
    _description = 'Project and Customer Stock Reservation Line'
    _order = 'id'

    reservation_id = fields.Many2one('aala.stock.reservation', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='reservation_id.company_id', store=True)
    product_id = fields.Many2one('product.product', required=True,
                                 domain="[('is_storable', '=', True)]")
    quantity = fields.Float(string='Quantity Requested', required=True, default=1.0,
                            digits='Product Unit')
    uom_id = fields.Many2one(related='product_id.uom_id', string='UoM')
    move_ids = fields.One2many('stock.move', 'aala_reservation_line_id', readonly=True)
    reserved_qty = fields.Float(string='Reserved Quantity', compute='_compute_reserved_qty',
                                digits='Product Unit')
    remaining_qty = fields.Float(string='Remaining Quantity', compute='_compute_reserved_qty',
                                 digits='Product Unit')

    @api.depends('quantity', 'move_ids.state', 'move_ids.quantity', 'move_ids.move_line_ids.quantity')
    def _compute_reserved_qty(self):
        for line in self:
            # Odoo 19: move.quantity is the assigned/reserved amount for open moves.
            line.reserved_qty = sum(m.quantity for m in line.move_ids
                                    if m.state in ('assigned', 'partially_available'))
            line.remaining_qty = max(0.0, line.quantity - line.reserved_qty)

    @api.constrains('quantity')
    def _check_quantity(self):
        for line in self:
            if float_compare(line.quantity, 0.0, precision_rounding=line.product_id.uom_id.rounding or 0.01) <= 0:
                raise ValidationError(_('Quantity must be greater than zero.'))

    def write(self, vals):
        if any(line.reservation_id.state != 'draft' for line in self):
            raise UserError(_('Reservation lines cannot be edited after confirmation.'))
        return super().write(vals)

    def unlink(self):
        if any(line.reservation_id.state != 'draft' for line in self):
            raise UserError(_('Reservation lines cannot be deleted after confirmation.'))
        return super().unlink()
