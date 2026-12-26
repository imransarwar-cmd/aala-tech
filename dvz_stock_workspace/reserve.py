from collections import defaultdict

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools import float_compare


def balances(record):
    """Read the reservation source, independent of the stock list's date or filters."""
    warehouse = record.warehouse_id
    products = record.line_ids.product_id
    if not warehouse or not warehouse.lot_stock_id or not products:
        return {}
    scoped = products.with_context(
        {}, allowed_company_ids=[warehouse.company_id.id],
        location=warehouse.lot_stock_id.id, compute_child=True,
    )
    return {p.id: (p.qty_available, p.free_qty) for p in scoped}


def summary(lines, amounts):
    """Count stock once per product and never add pieces to metres."""
    wanted = defaultdict(float)
    units = {}
    for line in lines:
        p = line.product_id
        if p:
            wanted[p.id] += line.quantity
            units[p.id] = p.uom_id
    totals = defaultdict(float)
    shortage = []
    for pid, qty in wanted.items():
        unit = units[pid]
        on_hand, available = amounts.get(pid, (0.0, 0.0))
        totals[unit] += on_hand
        if float_compare(qty, min(on_hand, available), precision_rounding=unit.rounding or 0.01) > 0:
            shortage.append(pid)
    return totals, shortage


def formatted(totals):
    return '  ·  '.join(('%s %s' % (format(round(qty, 6), ',.6f').rstrip('0').rstrip('.'), unit.name))
                       for unit, qty in totals.items()) or '—'


class ReserveLine(models.Model):
    _inherit = 'dvz.reserve.line'

    dvz_on_hand = fields.Float(string='On Hand Qty', compute='_dvz_quantities', digits='Product Unit')
    dvz_existing = fields.Float(string='Already Reserved', compute='_dvz_quantities', digits='Product Unit')
    dvz_spare = fields.Float(string='Spare Qty', compute='_dvz_quantities', digits='Product Unit')

    @api.depends('product_id', 'reservation_id.warehouse_id', 'reservation_id.company_id')
    @api.depends_context('dvz_wh_id')
    def _dvz_quantities(self):
        by_wh = defaultdict(list)
        for line in self:
            wh = line.reservation_id.warehouse_id or self.env['stock.warehouse'].browse(
                self.env.context.get('dvz_wh_id') or [])
            by_wh[wh].append(line)
        for wh, lines in by_wh.items():
            products = self.env['product.product'].browse(
                list({line.product_id.id for line in lines if line.product_id}))
            values = {}
            if wh and wh.lot_stock_id and products:
                scoped = products.with_context({}, allowed_company_ids=[wh.company_id.id],
                                               location=wh.lot_stock_id.id, compute_child=True)
                values = {p.id: (p.qty_available, p.free_qty) for p in scoped}
            for line in lines:
                hand, free = values.get(line.product_id.id, (0., 0.))
                line.dvz_on_hand = hand
                line.dvz_spare = free
                line.dvz_existing = hand - free


class Reserve(models.Model):
    _inherit = 'dvz.reserve'

    dvz_hand_text = fields.Char(string='On Hand Qty', compute='_dvz_summary')
    dvz_reserved_text = fields.Char(string='Reserved Qty', compute='_dvz_summary')
    dvz_warning = fields.Text(compute='_dvz_summary')
    dvz_balance_text = fields.Char(string='Outstanding', compute='_dvz_summary')

    @api.model
    def _dvz_default_warehouse(self):
        company = self.env.company
        wh_model = self.env['stock.warehouse']
        domain = [('company_id', '=', company.id)]
        pref = self.env.context.get('warehouse_id')
        loc = self.env.context.get('location')
        if isinstance(loc, int) and loc:
            warehouse = self.env['stock.location'].search([('id','=',loc)], limit=1).warehouse_id
            if warehouse and warehouse.company_id == company:
                return warehouse
        if isinstance(pref, int) and pref:
            return wh_model.search(domain + [('id','=',pref)], limit=1)
        warehouses = wh_model.search(domain, limit=2)
        return warehouses if len(warehouses) == 1 else wh_model

    @api.depends('warehouse_id','company_id','line_ids.product_id','line_ids.quantity',
                 'line_ids.reserved_qty','state')
    def _dvz_summary(self):
        for rec in self:
            lines = rec.line_ids.filtered('product_id')
            amounts = balances(rec)
            onhand, short = summary(lines, amounts)
            reserved, pending = defaultdict(float), defaultdict(float)
            for line in lines:
                unit = line.product_id.uom_id
                reserved[unit] += line.reserved_qty
                pending[unit] += max(0, line.quantity - line.reserved_qty)
            rec.dvz_hand_text = formatted(onhand) if rec.warehouse_id else '—'
            if rec.state == 'draft':
                for product in lines.product_id:
                    hand, free = amounts.get(product.id, (0., 0.))
                    reserved[product.uom_id] += hand - free
            rec.dvz_reserved_text = formatted(reserved) if rec.warehouse_id else '—'
            rec.dvz_balance_text = formatted(pending)
            rec.dvz_warning = False
            if rec.state == 'draft' and rec.warehouse_id and short:
                rec.dvz_warning = _('Insufficient stock for %s. Only available units can be reserved.') % (
                    ', '.join(self.env['product.product'].browse(short).mapped('display_name')))

    @api.onchange('warehouse_id')
    def _dvz_refresh_lines(self):
        self.line_ids._dvz_quantities()

    def action_dvz_confirm(self):
        return self._dvz_post(False)

    def action_dvz_partial(self):
        return self._dvz_post(True)

    def _dvz_post(self, allow_partial):
        self.ensure_one()
        self.check_access('write')
        if self.company_id != self.env.company or self.warehouse_id.company_id != self.company_id:
            raise UserError(_('Use a warehouse in your active company.'))
        self.env.cr.execute('SELECT id FROM dvz_reserve WHERE id=%s FOR UPDATE', [self.id])
        self.invalidate_recordset()
        if self.state != 'draft' or not self.line_ids:
            raise UserError(_('Open a draft with at least one product.'))
        if not (self.partner_id or self.project_id):
            raise UserError(_('Choose a customer, a project, or both.'))
        amounts = balances(self)
        _totals, short = summary(self.line_ids, amounts)
        if short and not allow_partial:
            raise UserError(_('Availability changed. Reopen the draft and confirm the shortage.'))
        # Invoke the existing stock reservation engine once. No direct quant writes.
        self.action_reserve()
        self.line_ids.invalidate_recordset(['reserved_qty', 'remaining_qty'])
        pending = self.line_ids.filtered(lambda l: float_compare(
            l.remaining_qty, 0, precision_rounding=l.product_id.uom_id.rounding or 0.01) > 0)
        if pending and not allow_partial:
            raise UserError(_('Odoo could not reserve the full amount. No reservation was posted. Check availability and tracking.'))
        self.invalidate_recordset(['dvz_reserved_text', 'dvz_balance_text','reserved_qty'])
        self.line_ids.product_id.invalidate_recordset(['dvz_alloc_project_ids','dvz_alloc_customer_ids',
                                                       'inventory_reserved_qty','free_qty','qty_available'])
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'title': self.name,
                'message': _('Reserved: %(actual)s. Outstanding: %(missing)s.',
                             actual=self.dvz_reserved_text, missing=self.dvz_balance_text),
                'type': 'warning' if pending else 'success',
                'sticky': bool(pending),
                'next': {'type':'ir.actions.act_window_close'},
            },
        }
