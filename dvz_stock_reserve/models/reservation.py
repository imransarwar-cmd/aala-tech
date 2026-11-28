from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare


class DvzReserve(models.Model):
    _name = 'dvz.reserve'
    _description = 'Project and Customer Stock Reservation'
    _order = 'id desc'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(default='New', readonly=True, copy=False, required=True, tracking=True)
    partner_id = fields.Many2one('res.partner', string='Customer', tracking=True)
    project_id = fields.Many2one('project.project', string='Project', tracking=True)
    warehouse_id = fields.Many2one('stock.warehouse', required=True, check_company=True, tracking=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    sale_reference = fields.Char(string='SO / Reference (Optional)')
    note = fields.Text()
    line_ids = fields.One2many('dvz.reserve.line', 'reservation_id', string='Products', copy=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('reserved', 'Reserved / Partially Reserved'),
        ('cancel', 'Released'),
    ], default='draft', required=True, readonly=True, copy=False, tracking=True)
    requested_qty = fields.Float(compute='_compute_totals', string='Requested Qty')
    reserved_qty = fields.Float(compute='_compute_totals', string='Reserved Qty')
    move_ids = fields.One2many('stock.move', 'dvz_reserve_id', string='Stock Moves', readonly=True)
    reserve_date = fields.Datetime(string='Reserved On', readonly=True, copy=False, tracking=True)
    release_date = fields.Datetime(string='Released On', readonly=True, copy=False, tracking=True)
    release_reference = fields.Char(string='Release Reference', readonly=True, copy=False, index=True, tracking=True)
    release_note = fields.Char(string='Release Reason / Reference', copy=False,
                               help='Optional site, ticket, approval or release reason. Enter before clicking Release.')
    delivery_picking_id = fields.Many2one('stock.picking', string='Delivery Transfer',
                                          readonly=True, copy=False, check_company=True)
    return_picking_id = fields.Many2one(
        'stock.picking', string='Return Transfer', readonly=True, copy=False, check_company=True,
        help='Validated return transfer generated when releasing a delivered reservation.')
    return_date = fields.Datetime(string='Physically Returned On', readonly=True, copy=False)
    delivery_status = fields.Selection([
        ('none', 'Not Prepared'),
        ('pending', 'Awaiting Validation'),
        ('done', 'Stock Deducted'),
        ('cancel', 'Delivery Cancelled'),
    ], string='Issue Status', compute='_compute_delivery_status')

    @api.depends('delivery_picking_id.state')
    def _compute_delivery_status(self):
        for rec in self:
            if not rec.delivery_picking_id:
                rec.delivery_status = 'none'
            elif rec.delivery_picking_id.state == 'done':
                rec.delivery_status = 'done'
            elif rec.delivery_picking_id.state == 'cancel':
                rec.delivery_status = 'cancel'
            else:
                rec.delivery_status = 'pending'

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
                vals['name'] = self.env['ir.sequence'].next_by_code('dvz.reserve') or 'New'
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
                    'description_picking': '%s - %s' % (rec.name, product.display_name),
                    'origin': rec.name,
                    'company_id': rec.company_id.id,
                    'product_id': product.id,
                    'product_uom_qty': line.quantity,
                    'product_uom': product.uom_id.id,
                    'location_id': src.id,
                    'location_dest_id': dest.id,
                    'picking_type_id': rec.warehouse_id.out_type_id.id,
                    'procure_method': 'make_to_stock',
                    'dvz_reserve_id': rec.id,
                    'dvz_reserve_line_id': line.id,
                    'dvz_project_id': rec.project_id.id,
                    'dvz_customer_id': rec.partner_id.id,
                })
                created_moves |= move
            created_moves._action_confirm(merge=False)
            # Do not use any direct stock.move.line writes. Core handles quant reservations.
            created_moves._action_assign()
            rec.write({'state': 'reserved', 'reserve_date': fields.Datetime.now()})
            rec.message_post(body=_('Stock reservation confirmed. On Hand inventory has not been deducted.'))
        return True

    def action_retry(self):
        for rec in self:
            if rec.state != 'reserved':
                raise UserError(_('Only confirmed reservations can be reassigned.'))
            if rec.delivery_picking_id:
                raise UserError(_('The delivery has already been prepared. Check its transfer in Inventory.'))
            moves = rec.move_ids.filtered(lambda m: m.state in ('confirmed', 'waiting', 'partially_available'))
            if moves:
                moves._action_assign()
                rec.message_post(body=_('Stock reservation availability checked again.'))
        return True

    def action_release(self):
        """Release in one operation; completed deliveries require a real physical return.

        Odoo creates the reverse picking with its standard stock return wizard,
        validates it with the standard picking action, and only then releases.
        A failed validation raises and rolls back the transaction atomically.
        """
        for rec in self:
            if rec.state != 'reserved':
                raise UserError(_('Only active reservations can be released.'))
            moves = rec.move_ids
            picking = rec.delivery_picking_id
            delivered = bool((picking and picking.state == 'done') or
                             any(move.state == 'done' for move in moves))
            return_picking = self.env['stock.picking']
            if delivered:
                if not self.env.user.has_group('stock.group_stock_manager'):
                    raise UserError(_('Only an Inventory Manager may complete an automatic physical return.'))
                if not picking or picking.state != 'done':
                    raise UserError(_('The delivery is incomplete or inconsistent. Review its stock moves first.'))
                if not moves or any(move.picking_id != picking for move in moves):
                    raise UserError(_('The delivery includes moves outside this reservation. Review it in Inventory.'))
                if picking.move_ids != moves:
                    raise UserError(_('The delivery contains stock moves not belonging to this reservation.'))
                if any(move.state != 'done' for move in moves):
                    raise UserError(_('All delivery lines must be completed before an automatic full return.'))
                if any(move.product_id.tracking != 'none' for move in moves):
                    raise UserError(_(
                        'This delivery includes lot/serial tracked products. '
                        'Verify the physically received lots/serials using the Inventory Return screen. '
                        'Automatic release is disabled to avoid returning the wrong serial numbers.'
                    ))
                if (picking.location_id != rec.warehouse_id.lot_stock_id or
                        any(move.location_id != rec.warehouse_id.lot_stock_id for move in moves)):
                    raise UserError(_('Original delivery location does not match the selected warehouse.'))
                # Prevent a second return or a conflict with an existing partial return.
                prior_returns = self.env['stock.picking'].search([
                    ('return_id', '=', picking.id), ('state', '!=', 'cancel')
                ])
                if prior_returns:
                    raise UserError(_(
                        'Existing return transfer(s) found for %s: %s. '
                        'Complete/reconcile them in Inventory before releasing.'
                    ) % (picking.name, ', '.join(prior_returns.mapped('name'))))
                wizard = self.env['stock.return.picking'].with_company(rec.company_id).with_context(
                    active_model='stock.picking', active_id=picking.id, active_ids=[picking.id]
                ).create({'picking_id': picking.id})
                result = wizard.action_create_returns_all()
                if not isinstance(result, dict) or not result.get('res_id'):
                    raise UserError(_('Odoo could not create the stock return. Release was cancelled.'))
                return_picking = self.env['stock.picking'].browse(result['res_id']).exists()
                if not return_picking or return_picking.return_id != picking:
                    raise UserError(_('The generated return is not linked to the original delivery.'))
                if return_picking.location_dest_id != rec.warehouse_id.lot_stock_id:
                    raise UserError(_(
                        'The return is configured to receive into %s, not %s. '
                        'Review the warehouse return route before automatic release.'
                    ) % (return_picking.location_dest_id.display_name,
                         rec.warehouse_id.lot_stock_id.display_name))
                # Only a complete return is allowed for this one-click workflow.
                if len(return_picking.move_ids) != len(moves):
                    raise UserError(_('Return lines do not match original delivery lines.'))
                for ret_move in return_picking.move_ids:
                    original = ret_move.origin_returned_move_id
                    if original not in moves or original.product_id != ret_move.product_id:
                        raise UserError(_('Unexpected product in generated return.'))
                    if float_compare(ret_move.product_uom_qty, original.quantity,
                                     precision_rounding=ret_move.product_uom.rounding) != 0:
                        raise UserError(_('Return quantity differs from delivered quantity for %s.') %
                                        ret_move.product_id.display_name)
                    # Odoo 19 uses move.quantity for quantity to process.
                    ret_move.quantity = ret_move.product_uom_qty
                # Normal Odoo validation: no direct SQL, no stock.quant edits, no shortcuts.
                validation_result = return_picking.button_validate()
                if return_picking.state != 'done':
                    raise UserError(_(
                        'Return %s needs further Inventory validation. '
                        'No reservation release was recorded.'
                    ) % return_picking.name)
                rec.write({
                    'return_picking_id': return_picking.id,
                    'return_date': fields.Datetime.now(),
                })
            else:
                if picking and picking.state != 'cancel':
                    other_moves = picking.move_ids - moves
                    if other_moves:
                        raise UserError(_(
                            'Delivery %s contains unrelated stock moves. Cannot auto-cancel.'
                        ) % picking.name)
                    picking.action_cancel()
                    if picking.state != 'cancel':
                        raise UserError(_('Pending delivery could not be cancelled.'))
                active_moves = moves.filtered(lambda move: move.state not in ('cancel', 'done'))
                if active_moves:
                    active_moves._action_cancel()
                if any(move.state != 'cancel' for move in moves):
                    raise UserError(_('Reservation moves were not fully cancelled.'))

            release_ref = self.env['ir.sequence'].next_by_code('dvz.reserve.release')
            if not release_ref:
                raise UserError(_('Release sequence is missing. Upgrade DVZ Stock Reserve.'))
            rec.write({
                'state': 'cancel',
                'release_date': fields.Datetime.now(),
                'release_reference': release_ref,
            })
            rec.message_post(body=_(
                'Reservation released: %s. Reservation: %s. Delivery: %s. '
                'Return: %s. Physical stock returned: %s. Reason/reference: %s.'
            ) % (release_ref, rec.name, picking.name if picking else '-',
                 return_picking.name if return_picking else '-',
                 _('Yes') if delivered else _('Not required; only unreserved'),
                 rec.release_note or _('Not provided')))
        return True

    def action_view_return(self):
        self.ensure_one()
        if not self.return_picking_id:
            raise UserError(_('No return transfer is linked to this reservation.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Return Transfer'),
            'res_model': 'stock.picking',
            'view_mode': 'form',
            'res_id': self.return_picking_id.id,
            'target': 'current',
        }

    def action_prepare_delivery(self):
        """Create a standard outgoing picking for existing, fully reserved moves.

        The button does not move quants: only Inventory's Validate does that.
        No direct stock.move.line or stock.quant modifications.
        """
        self.ensure_one()
        self.check_access('write')
        if self.state != 'reserved':
            raise UserError(_('Confirm and reserve stock before preparing a delivery.'))
        if self.delivery_picking_id:
            return self.action_view_delivery()
        if not self.partner_id:
            raise UserError(_('Select a Customer before preparing an outgoing delivery.'))
        moves = self.move_ids
        if not moves:
            raise UserError(_('No stock moves were found for this reservation.'))
        if any(m.state != 'assigned' for m in moves):
            raise UserError(_('All lines must be fully reserved before preparing the delivery. Use Retry Available Stock first.'))
        for move in moves:
            if float_compare(move.quantity, move.product_uom_qty,
                             precision_rounding=move.product_uom.rounding) != 0:
                raise UserError(_('Not all quantities are reserved for %s.') % move.product_id.display_name)
            if move.location_id != self.warehouse_id.lot_stock_id:
                raise UserError(_('Reservation source location has changed; review the stock move before proceeding.'))
            if move.product_id.tracking != 'none':
                assigned_lines = move.move_line_ids.filtered(lambda line: line.quantity > 0)
                if not assigned_lines or any(not line.lot_id for line in assigned_lines):
                    raise UserError(_('Assign valid lots/serials for %s before delivering.') % move.product_id.display_name)
        picking_type = self.warehouse_id.out_type_id
        if picking_type.default_location_src_id and picking_type.default_location_src_id != self.warehouse_id.lot_stock_id:
            raise UserError(_('This warehouse uses a multi-step delivery route. Use the normal Inventory delivery workflow; automatic preparation is not supported for this warehouse.'))
        customer_location = self.env.ref('stock.stock_location_customers')
        picking = self.env['stock.picking'].with_company(self.company_id).create({
            'picking_type_id': picking_type.id,
            'partner_id': self.partner_id.id,
            'origin': self.name,
            'company_id': self.company_id.id,
            'location_id': self.warehouse_id.lot_stock_id.id,
            'location_dest_id': customer_location.id,
        })
        moves.write({'picking_id': picking.id})
        self.delivery_picking_id = picking.id
        self.message_post(body=_('Delivery %s prepared. Physical On Hand is unchanged until the transfer is validated in Inventory.') % picking.name)
        return self.action_view_delivery()

    def action_view_delivery(self):
        self.ensure_one()
        if not self.delivery_picking_id:
            raise UserError(_('No delivery has been prepared yet.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Delivery Transfer'),
            'res_model': 'stock.picking',
            'view_mode': 'form',
            'res_id': self.delivery_picking_id.id,
            'target': 'current',
        }

    def action_partial_release(self):
        self.ensure_one()
        if self.state != 'reserved' or self.delivery_picking_id and self.delivery_picking_id.state == 'done':
            raise UserError(_('Partial release is available only before delivery validation. Completed deliveries require a stock return.'))
        moves = self.move_ids.filtered(lambda m: m.state not in ('done','cancel') and m.quantity > 0)
        if not moves:
            raise UserError(_('No currently reserved quantities to release.'))
        return moves.action_dvz_partial_release()

    def action_view_moves(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reservation Stock Moves'),
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('dvz_reserve_id', '=', self.id)],
            'context': {'create': False, 'edit': False, 'delete': False},
        }


class DvzReserveLine(models.Model):
    _name = 'dvz.reserve.line'
    _description = 'Project and Customer Stock Reservation Line'
    _order = 'id'

    reservation_id = fields.Many2one('dvz.reserve', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='reservation_id.company_id', store=True)
    product_id = fields.Many2one('product.product', required=True,
                                 domain="[('is_storable', '=', True)]")
    quantity = fields.Float(string='Quantity Requested', required=True, default=1.0,
                            digits='Product Unit')
    uom_id = fields.Many2one(related='product_id.uom_id', string='UoM')
    move_ids = fields.One2many('stock.move', 'dvz_reserve_line_id', readonly=True)
    reserved_qty = fields.Float(string='Reserved Quantity', compute='_compute_reserved_qty',
                                digits='Product Unit')
    remaining_qty = fields.Float(string='Remaining Quantity', compute='_compute_reserved_qty',
                                 digits='Product Unit')

    @api.depends('quantity', 'move_ids.state', 'move_ids.quantity')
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
