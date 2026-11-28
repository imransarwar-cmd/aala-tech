from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    dvz_reservation_id = fields.Many2one(
        'dvz.stock.reservation', string='Manual Reservation', copy=False,
        index=True, ondelete='restrict')
    dvz_reservation_line_id = fields.Many2one(
        'dvz.stock.reservation.line', string='Manual Reservation Line',
        copy=False, ondelete='restrict')
    dvz_project_id = fields.Many2one('project.project', string='Reserved for Project',
                                     index=True, copy=False)
    dvz_customer_id = fields.Many2one('res.partner', string='Reserved for Customer',
                                      index=True, copy=False)
    dvz_report_customer_id = fields.Many2one(
        'res.partner', string='Customer', compute='_compute_dvz_report_customer',
        store=True, index=True)
    dvz_report_project_id = fields.Many2one(
        'project.project', string='Project', compute='_compute_dvz_report_project',
        store=True, index=True)
    dvz_reserved_qty = fields.Float(
        string='Reserved Qty', compute='_compute_dvz_reserved_qty', digits='Product Unit')

    @api.depends('dvz_customer_id', 'dvz_reservation_id.partner_id',
                 'picking_id.partner_id', 'sale_line_id.order_id.partner_id')
    def _compute_dvz_report_customer(self):
        for move in self:
            move.dvz_report_customer_id = (
                move.dvz_customer_id or move.dvz_reservation_id.partner_id
                or move.sale_line_id.order_id.partner_id
                or move.picking_id.partner_id
            )

    @api.depends('dvz_project_id', 'dvz_reservation_id.project_id',
                 'sale_line_id.order_id')
    def _compute_dvz_report_project(self):
        for move in self:
            project = move.dvz_project_id or move.dvz_reservation_id.project_id
            # Site-specific Odoo installations may add a project_id on sale.order.
            if not project and move.sale_line_id:
                order = move.sale_line_id.order_id
                if 'project_id' in order._fields:
                    project = order.project_id
            move.dvz_report_project_id = project

    @api.depends('state', 'quantity')
    def _compute_dvz_reserved_qty(self):
        for move in self:
            move.dvz_reserved_qty = (move.quantity if move.state in
                                     ('assigned', 'partially_available') else 0.0)

    def _action_done(self, cancel_backorder=False):
        if self.filtered('dvz_reservation_id'):
            from odoo.exceptions import UserError
            from odoo import _
            raise UserError(_('Manual reservation stock moves cannot be validated. Release the reservation first and create a normal delivery/transfer.'))
        return super()._action_done(cancel_backorder=cancel_backorder)
