"""Read the original SO rows without building or changing costing records."""
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.dvz_project_delivery_cost.models.extension import _header_account


class DeliveryCostSummary(models.TransientModel):
    _inherit = 'dvz.delivery.cost.summary'

    dvz_pdc_all_line_ids = fields.Many2many(
        'sale.order.line', string='All SO Lines',
        compute='_compute_dvz_pdc_lines', compute_sudo=False, store=False, readonly=True,
    )
    dvz_pdc_row_count = fields.Integer(
        string='All rows', compute='_compute_dvz_pdc_lines', compute_sudo=False,
    )
    dvz_pdc_item_count = fields.Integer(
        string='Items and services', compute='_compute_dvz_pdc_lines', compute_sudo=False,
    )

    @api.depends('company_id', 'account_id', 'sale_order_id', 'order_ids',
                 'order_ids.state', 'order_ids.order_line', 'order_ids.order_line.sequence',
                 'order_ids.order_line.display_type', 'order_ids.order_line.is_downpayment')
    @api.depends_context('uid', 'company')
    def _compute_dvz_pdc_lines(self):
        # The parent wizard already resolved the confirmed orders for this account.
        # Restrict a selected SO to that same set, even during a form onchange.
        Sale = self.env['sale.order']
        Line = self.env['sale.order.line']
        can_read = Sale.has_access('read') and Line.has_access('read')
        for wizard in self:
            lines = Line.browse([])
            scope = wizard.order_ids
            if wizard.sale_order_id:
                scope = scope & wizard.sale_order_id
            if (can_read and scope and wizard.account_id and wizard.company_id
                    and wizard.company_id in self.env.companies):
                orders = Sale.search([
                    ('id', 'in', scope.ids),
                    ('company_id', '=', wizard.company_id.id),
                    ('state', '=', 'sale'),
                ]).filtered(lambda order: _header_account(order) == wizard.account_id)
                if orders:
                    # No join to posted costs, POs, products, invoices or deliveries.
                    lines = Line.search([
                        ('order_id', 'in', orders.ids),
                        ('company_id', '=', wizard.company_id.id),
                        ('product_id', '!=', False), ('display_type', '=', False),
                        ('is_downpayment', '=', False),
                    ], order='order_id, sequence, id')
            wizard.dvz_pdc_all_line_ids = lines
            wizard.dvz_pdc_row_count = len(lines)
            wizard.dvz_pdc_item_count = len(lines)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    dvz_pdc_number = fields.Integer(
        string='No.', compute='_compute_dvz_pdc_number', compute_sudo=False,
        help='Position within the sales order, including headings, notes and down payments.',
    )
    dvz_pdc_kind = fields.Char(
        string='Line type', compute='_compute_dvz_pdc_quantities', compute_sudo=False,
    )
    dvz_pdc_remaining = fields.Float(
        string='Remaining', digits='Product Unit',
        compute='_compute_dvz_pdc_quantities', compute_sudo=False,
        help='Ordered minus the delivered quantity on this sales order line. A negative balance means overdelivery.',
    )
    dvz_pdc_delivery_refs = fields.Char(
        string='Deliveries / returns', compute='_compute_dvz_pdc_delivery_refs',
        compute_sudo=False, help='Completed customer transfers linked to this exact SO line and visible to you.',
    )

    @api.depends('order_id', 'order_id.order_line', 'order_id.order_line.sequence')
    @api.depends_context('uid', 'company')
    def _compute_dvz_pdc_number(self):
        positions = {}
        for order in self.mapped('order_id'):
            rows = order.order_line.sorted(key=lambda item: (item.sequence, item._origin.id or 0))
            positions.update({row.id: n for n, row in enumerate(rows, 1)})
        for line in self:
            line.dvz_pdc_number = positions.get(line.id, 0)

    @api.depends('display_type', 'is_downpayment', 'product_id.type',
                 'product_uom_qty', 'qty_delivered')
    @api.depends_context('lang')
    def _compute_dvz_pdc_quantities(self):
        for line in self:
            if line.display_type == 'line_note':
                kind = _('Note')
            elif line.display_type == 'line_subsection':
                kind = _('Subsection')
            elif line.display_type:
                kind = _('Section')
            elif line.is_downpayment:
                kind = _('Down payment')
            elif line.product_id and line.product_id.type == 'service':
                kind = _('Service')
            else:
                kind = _('Item')
            line.dvz_pdc_kind = kind
            # These quantities are already in the same SO line UoM. Never add
            # stock moves to qty_delivered or pool repeated product rows.
            line.dvz_pdc_remaining = (
                0.0 if line.display_type or line.is_downpayment
                else (line.product_uom_qty or 0.0) - (line.qty_delivered or 0.0)
            )

    def _dvz_pdc_transfers(self):
        """Look up exact line links in batches, without broad product matching."""
        Move = self.env['stock.move']
        Picking = self.env['stock.picking']
        if not self or not Move.has_access('read') or not Picking.has_access('read'):
            return {}
        line_companies = {
            line.id: line.company_id.id for line in self
            if line.id and not line.display_type and not line.is_downpayment
            and line.company_id in self.env.companies
        }
        if not line_companies:
            return {}
        ids = list(line_companies)
        moves = Move.search([
            ('company_id', 'in', sorted(set(line_companies.values()))),
            ('state', '=', 'done'), ('picking_id', '!=', False),
            '|', ('sale_line_id', 'in', ids),
                 ('origin_returned_move_id.sale_line_id', 'in', ids),
            '|', ('location_dest_id.usage', '=', 'customer'),
                 ('location_id.usage', '=', 'customer'),
        ])
        links = defaultdict(set)
        for move in moves:
            outbound = move.location_dest_id.usage == 'customer'
            inbound = move.location_id.usage == 'customer'
            if outbound == inbound:
                continue
            source = move.sale_line_id
            if inbound and move.origin_returned_move_id:
                source = move.origin_returned_move_id.sale_line_id or source
            if source and line_companies.get(source.id) == move.company_id.id:
                links[move.picking_id.id].add(source.id)
        if not links:
            return {}
        results = defaultdict(list)
        for picking in Picking.search([
            ('id', 'in', list(links)), ('state', '=', 'done'),
            ('company_id', 'in', sorted(set(line_companies.values()))),
        ], order='date_done, id'):
            for line_id in links[picking.id]:
                if picking.company_id.id == line_companies[line_id]:
                    results[line_id].append(picking)
        return results

    @api.depends('move_ids', 'move_ids.state', 'move_ids.picking_id',
                 'move_ids.picking_id.state', 'move_ids.picking_id.name')
    @api.depends_context('uid', 'company')
    def _compute_dvz_pdc_delivery_refs(self):
        try:
            by_line = self._dvz_pdc_transfers()
        except AccessError:
            # A restricted warehouse document must not block the SO quantities.
            by_line = {}
        for line in self:
            line.dvz_pdc_delivery_refs = ', '.join(
                picking.name for picking in by_line.get(line.id, ())
            ) or False

    def _dvz_pdc_check_line(self):
        self.ensure_one()
        self.check_access('read')
        self.order_id.check_access('read')
        if self.company_id not in self.env.companies:
            raise AccessError(_('This sales order belongs to a company outside your current selection.'))

    def action_dvz_pdc_open_transfers(self):
        self._dvz_pdc_check_line()
        pickings = self._dvz_pdc_transfers().get(self.id, ())
        if not pickings:
            raise UserError(_('There are no visible completed transfers for this sales order line.'))
        action = {
            'type': 'ir.actions.act_window', 'name': _('Deliveries and returns'),
            'res_model': 'stock.picking', 'view_mode': 'list,form',
            'domain': [('id', 'in', [p.id for p in pickings])],
            'context': {'create': False, 'edit': False, 'delete': False},
            'target': 'current',
        }
        if len(pickings) == 1:
            action.update(view_mode='form', res_id=pickings[0].id)
        return action

    def action_dvz_pdc_line_details(self):
        self._dvz_pdc_check_line()
        view = self.env.ref('dvz_project_so_lines.view_dvz_pdc_line_details')
        return {
            'type': 'ir.actions.act_window',
            'name': _('%(order)s / Line %(number)s',
                      order=self.order_id.name, number=self.dvz_pdc_number),
            'res_model': 'sale.order.line', 'res_id': self.id,
            'view_mode': 'form', 'views': [(view.id, 'form')],
            'target': 'new',
            'context': {
                'create': False, 'edit': False, 'delete': False,
                'duplicate': False, 'form_view_initial_mode': 'view',
            },
        }
