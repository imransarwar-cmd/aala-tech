from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    aala_reservation_id = fields.Many2one('aala.stock.reservation',
                                          string='Aala Manual Reservation',
                                          readonly=True, copy=False, index=True, ondelete='restrict')
    aala_reservation_line_id = fields.Many2one('aala.stock.reservation.line',
                                               string='Aala Reservation Line',
                                               readonly=True, copy=False, index=True, ondelete='restrict')
    aala_project_id = fields.Many2one('project.project', string='Reserved For Project',
                                      readonly=True, copy=False, index=True)
    aala_customer_id = fields.Many2one('res.partner', string='Reserved For Customer',
                                       readonly=True, copy=False, index=True)
    aala_report_customer_id = fields.Many2one('res.partner', string='Customer (Reporting)',
                                             compute='_compute_aala_report_customer', store=True, index=True)

    @api.depends('aala_customer_id', 'partner_id', 'picking_id.partner_id')
    def _compute_aala_report_customer(self):
        for move in self:
            move.aala_report_customer_id = (move.aala_customer_id or move.picking_id.partner_id or move.partner_id)
