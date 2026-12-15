"""Project Costing companion. Only wizard-specific reporting rows are saved."""
import base64
from collections import defaultdict
from functools import lru_cache
import logging

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.dvz_project_delivery_cost.models.cost_summary import (
    _line_uom, _normalized_quantity, _po_project_percent, _report_rate, _report_stock_balance,
    _source_action,
)
from .so_allocation import allocate_product, known_sum
from .so_workbook import render_lines_xlsx
from .column_export import render_selected_xlsx

_logger = logging.getLogger(__name__)


class CostSalesOrderLine(models.TransientModel):
    _name = 'dvz.delivery.cost.so.line'
    _description = 'Project Costing Sales Order Line'
    _order = 'row_number, id'
    _rec_name = 'product_name'

    wizard_id = fields.Many2one('dvz.delivery.cost.summary', required=True, ondelete='cascade', index=True)
    sale_line_id = fields.Many2one('sale.order.line', required=True, ondelete='cascade', readonly=True)
    row_number = fields.Integer(string='No.', readonly=True)
    currency_id = fields.Many2one(related='wizard_id.currency_id', compute_sudo=False)
    product_id = fields.Many2one('product.product', readonly=True)
    product_name = fields.Char(string='Product', readonly=True)
    dvz_product_code = fields.Char(string='Product Code', readonly=True)
    dvz_product_description = fields.Char(string='Description', readonly=True)
    description = fields.Text(readonly=True)
    date = fields.Date(readonly=True)
    uom_id = fields.Many2one('uom.uom', readonly=True)
    category = fields.Selection([('direct', 'Direct Cost'), ('indirect', 'Indirect Cost'),
                                 ('mixed', 'Direct + Indirect')], readonly=True)
    expense_account_id = fields.Many2one('account.account', string='Expense Account (no product)', readonly=True)
    report_warning = fields.Text(string='Remarks', readonly=True)
    quantity_warning = fields.Text(readonly=True)
    amount = fields.Monetary(readonly=True)
    direct_cost = fields.Monetary(readonly=True)
    indirect_cost = fields.Monetary(readonly=True)
    quantity = fields.Float(readonly=True)
    accounting_quantity_valid = fields.Boolean(readonly=True)
    source_count = fields.Integer(readonly=True)
    source_line_ids = fields.Many2many('dvz.delivery.cost.summary.line', 'dvz_pdc_so_source_rel',
                                      'so_row_id', 'source_id', readonly=True)
    partner_ids = fields.Many2many('res.partner', 'dvz_pdc_so_partner_rel',
                                   'so_row_id', 'partner_id', readonly=True)
    report_purchase_ids = fields.Many2many('purchase.order', 'dvz_pdc_so_po_rel',
                                           'so_row_id', 'po_id', readonly=True)
    move_ids = fields.Many2many('account.move', 'dvz_pdc_so_bill_rel',
                                'so_row_id', 'bill_id', readonly=True)
    has_so_delivery_moves = fields.Boolean(readonly=True)
    report_stock_rate = fields.Float(readonly=True, digits=(16, 8))
    report_so_ordered_qty = fields.Float(readonly=True)
    report_so_ordered_qty_valid = fields.Boolean(readonly=True)
    report_so_delivered_qty = fields.Float(readonly=True)
    report_so_delivered_qty_valid = fields.Boolean(readonly=True)
    report_so_to_deliver_qty = fields.Float(readonly=True)
    report_so_to_deliver_qty_valid = fields.Boolean(readonly=True)
    report_po_ordered_qty = fields.Float(readonly=True)
    report_po_ordered_qty_valid = fields.Boolean(readonly=True)
    report_po_received_qty = fields.Float(readonly=True)
    report_po_received_qty_valid = fields.Boolean(readonly=True)
    report_po_to_receive_qty = fields.Float(readonly=True)
    report_po_to_receive_qty_valid = fields.Boolean(readonly=True)
    report_qty_to_order = fields.Float(readonly=True)
    report_qty_to_order_valid = fields.Boolean(readonly=True)
    report_stock_qty = fields.Float(readonly=True)
    report_stock_qty_valid = fields.Boolean(readonly=True)
    report_unit_cost = fields.Float(readonly=True, digits=(16, 8))
    report_unit_cost_valid = fields.Boolean(readonly=True)
    report_po_ordered_amount = fields.Float(readonly=True, digits=(16, 8))
    report_po_ordered_amount_valid = fields.Boolean(readonly=True)
    report_so_delivered_amount = fields.Float(readonly=True, digits=(16, 8))
    report_so_delivered_amount_valid = fields.Boolean(readonly=True)
    report_stock_amount = fields.Float(readonly=True, digits=(16, 8))
    report_stock_amount_valid = fields.Boolean(readonly=True)

    receipt_stock_qty = fields.Float(readonly=True)
    receipt_stock_qty_valid = fields.Boolean(readonly=True)
    po_received_amount = fields.Monetary(readonly=True)
    po_received_amount_valid = fields.Boolean(readonly=True)
    po_full_ordered_qty = fields.Float(readonly=True)
    po_full_ordered_quantity_valid = fields.Boolean(readonly=True)
    po_full_received_qty = fields.Float(readonly=True)
    po_full_received_quantity_valid = fields.Boolean(readonly=True)

    dvz_line_info = fields.Json(compute='_compute_dvz_line_info', compute_sudo=False)

    @api.depends('sale_line_id', 'sale_line_id.name', 'sale_line_id.order_id.name',
                 'sale_line_id.dvz_pdc_number', 'sale_line_id.product_uom_id.name',
                 'sale_line_id.product_uom_qty', 'sale_line_id.qty_delivered',
                 'sale_line_id.dvz_pdc_delivery_refs')
    @api.depends_context('uid', 'company', 'lang')
    def _compute_dvz_line_info(self):
        # Native quantities and transfers are specific to this sales line.
        # Prefetch across the loaded page and respect the current user's access.
        for row in self:
            line = row.sale_line_id
            row.dvz_line_info = {
                'order': line.order_id.name or '', 'position': line.dvz_pdc_number,
                'description': line.name or '', 'unit': line.product_uom_id.name or '',
                'ordered': line.product_uom_qty or 0.0, 'delivered': line.qty_delivered or 0.0,
                'remaining': line.dvz_pdc_remaining,
                'transfers': line.dvz_pdc_delivery_refs or '',
            } if line else False

    def _dvz_pdc_check_access(self):
        self.ensure_one()
        self.check_access('read')
        self.wizard_id.check_access('read')
        self.sale_line_id._dvz_pdc_check_line()
        if self.wizard_id.company_id != self.sale_line_id.company_id:
            raise AccessError(_('The sales order company does not match the report.'))

    def action_dvz_pdc_line_details(self):
        self._dvz_pdc_check_access()
        return self.sale_line_id.action_dvz_pdc_line_details()

    def action_open_so_delivered_moves(self):
        self._dvz_pdc_check_access()
        return self.sale_line_id.action_dvz_pdc_open_transfers()

    def action_open_report_purchases(self):
        self._dvz_pdc_check_access()
        return _source_action(self.report_purchase_ids, _('Purchase Orders'))

    def action_open_bills(self):
        self._dvz_pdc_check_access()
        return _source_action(self.move_ids, _('Bills / Journals'))


def _sale_targets(record):
    """Use only real sale.order.line relations installed in this database."""
    if record:
        for key in ('sale_line_id', 'sale_line_ids'):
            field = record._fields.get(key)
            if field and getattr(field, 'comodel_name', '') == 'sale.order.line' and record[key]:
                return tuple(record[key].ids)
    return ()


def _set_ids(records):
    return [fields.Command.set(sorted({identifier for identifier in records if identifier}))]


def _so_move_totals(moves, sale_products):
    """One completed transfer can contain several moves for several SO lines."""
    parts = defaultdict(list)
    for move in moves:
        outbound = move.location_dest_id.usage == 'customer'
        inbound = move.location_id.usage == 'customer'
        if outbound == inbound:
            continue
        original = move.origin_returned_move_id
        sale = (original.sale_line_id if inbound and original else False) or move.sale_line_id
        if not sale or sale_products.get(sale.id) != move.product_id.id:
            continue
        qty = _normalized_quantity(move.quantity, _line_uom(move), move.product_id.uom_id)
        parts[sale.id].append(None if qty is None else (-qty if inbound else qty))
    return {sid: known_sum(values) for sid, values in parts.items()}


def _purchase_values(po, account, linked_ids):
    share = _po_project_percent(po, account) / 100.0
    if share <= 0:
        return None
    unit = _line_uom(po)
    target = po.product_id.uom_id
    full = _normalized_quantity(po.product_qty, unit, target)
    received = _normalized_quantity(po.qty_received, unit, target)
    price = _report_rate(po.price_subtotal, full, po.order_id.currency_id.name)
    return {
        'id': po.id, 'order_id': po.order_id.id, 'targets': _sale_targets(po),
        'ordered': full * share if full is not None else None,
        'received': received * share if received is not None else None,
        'amount': price * full * share if price is not None else None,
        'linked': po.id in linked_ids, 'full_ordered': full, 'full_received': received,
    }


def _account_values(line):
    return {
        'id': line.id, 'amount': line.amount, 'category': line.category,
        'quantity': _normalized_quantity(line.quantity, line.uom_id, line.product_id.uom_id),
        'targets': _sale_targets(line.journal_item_id) or _sale_targets(line.po_line_id),
        'date': line.date, 'partner_id': line.partner_id.id, 'move_id': line.move_id.id,
        'description': line.description,
    }


def _line_values(number, sale, row, has_moves):
    product = sale.product_id
    sources = row['sources']
    descriptions = dict.fromkeys(item['description'] for item in sources if item['description'])
    values = {
        'row_number': number, 'sale_line_id': sale.id, 'product_id': product.id,
        'product_name': product.name or sale.name or '', 'dvz_product_description': product.name,
        'dvz_product_code': product.default_code or '', 'uom_id': product.uom_id.id,
        'description': '\n'.join(descriptions) or sale.name or '',
        'date': max((s['date'] for s in sources if s['date']), default=False),
        'category': row['category'], 'report_warning': '\n'.join(row['warnings']),
        'amount': row['amount'], 'direct_cost': row['direct_cost'], 'indirect_cost': row['indirect_cost'],
        'source_count': len(sources), 'source_line_ids': _set_ids(s['id'] for s in sources),
        'partner_ids': _set_ids(s['partner_id'] for s in sources),
        'move_ids': _set_ids(s['move_id'] for s in sources),
        'report_purchase_ids': _set_ids(po['order_id'] for po in row['orders']),
        'has_so_delivery_moves': has_moves, 'report_stock_rate': row['report_stock_rate'],
        'quantity_warning': (_('Accounting quantity has an incompatible unit.')
                             if row['quantity'] is None else ''),
    }
    for name, value in row['report'].items():
        values['report_' + name] = value if value is not None else 0.0
        values['report_' + name + '_valid'] = value is not None
    for name, valid in (
        ('quantity', 'accounting_quantity_valid'),
        ('po_full_ordered_qty', 'po_full_ordered_quantity_valid'),
        ('po_full_received_qty', 'po_full_received_quantity_valid'),
        ('po_received_amount', 'po_received_amount_valid'),
        ('receipt_stock_qty', 'receipt_stock_qty_valid'),
    ):
        values[name] = row[name] if row[name] is not None else 0.0
        values[valid] = row[name] is not None
    return values


class CostSummarySOReport(models.TransientModel):
    _inherit = 'dvz.delivery.cost.summary'

    dvz_pdc_product_line_ids = fields.One2many(
        'dvz.delivery.cost.so.line', 'wizard_id', string='All SO Lines', readonly=True)
    dvz_pdc_scope = fields.Char(readonly=True)
    dvz_pdc_ready = fields.Boolean(compute='_compute_dvz_pdc_ready', compute_sudo=False)
    dvz_pdc_display_count = fields.Integer(readonly=True)
    dvz_pdc_issue = fields.Char(readonly=True)
    dvz_pdc_xlsx = fields.Binary(attachment=False, readonly=True)
    dvz_pdc_xlsx_name = fields.Char(readonly=True)

    dvz_pdc_template_id = fields.Many2one(
        'dvz.pdc.export.template', string='Excel template', ondelete='set null',
        help='Leave empty for the full All SO Lines workbook.')

    @api.onchange('company_id')
    def _dvz_pdc_reset_template(self):
        if self.dvz_pdc_template_id and self.dvz_pdc_template_id.company_id != self.company_id:
            self.dvz_pdc_template_id = False

    def _dvz_pdc_template_dialog(self, template=None):
        self.ensure_one()
        self.check_access('write')
        if self.company_id not in self.env.companies:
            raise AccessError(_('Choose a company you can access.'))
        view = self.env.ref('dvz_project_so_lines.view_dvz_pdc_export_template_form')
        action = {
            'type': 'ir.actions.act_window',
            'name': _('Edit Excel Template') if template else _('New Excel Template'),
            'res_model': 'dvz.pdc.export.template', 'view_mode': 'form',
            'views': [(view.id, 'form')], 'target': 'new',
            'context': {'default_company_id': self.company_id.id,
                        'dvz_pdc_wizard_id': self.id, 'form_view_initial_mode': 'edit'},
        }
        if template:
            template._for_report(self)
            action['res_id'] = template.id
        return action

    def action_dvz_pdc_new_template(self):
        return self._dvz_pdc_template_dialog()

    def action_dvz_pdc_edit_template(self):
        self.ensure_one()
        if not self.dvz_pdc_template_id:
            raise UserError(_('Choose a saved Excel template to edit.'))
        return self._dvz_pdc_template_dialog(self.dvz_pdc_template_id)

    def _dvz_pdc_scope_key(self):
        self.ensure_one()
        return '%s/%s/%s' % (self.company_id.id, self.account_id.id, self.sale_order_id.id or 0)

    @api.depends('company_id', 'account_id', 'sale_order_id', 'dvz_pdc_scope')
    @api.depends_context('company', 'uid')
    def _compute_dvz_pdc_ready(self):
        for wizard in self:
            wizard.dvz_pdc_ready = bool(wizard.dvz_pdc_scope and
                                        wizard.dvz_pdc_scope == wizard._dvz_pdc_scope_key() and
                                        wizard.company_id in self.env.companies)

    def _dvz_pdc_values(self):
        self.ensure_one()
        lines = self.dvz_pdc_all_line_ids.sorted(key=lambda s: (s.order_id.id, s.sequence, s.id))
        if not lines:
            return []
        products = {line.product_id.id: line.product_id for line in lines}
        product_ids = list(products)
        orders = self.sale_order_id or self.order_ids
        closed = bool(orders) and all(order.locked for order in orders)
        moves = self.env['stock.move'].search([
            ('company_id', '=', self.company_id.id), ('state', '=', 'done'),
            ('picking_id', '!=', False), ('product_id', 'in', product_ids),
            '|', ('sale_line_id', 'in', lines.ids),
                 ('origin_returned_move_id.sale_line_id', 'in', lines.ids),
        ])
        delivered = _so_move_totals(moves, {line.id: line.product_id.id for line in lines})
        sales = defaultdict(list)
        for line in lines:
            uom, product = _line_uom(line), line.product_id
            native = _normalized_quantity(line.qty_delivered, uom, product.uom_id)
            # For stock, use Product Summary's completed moves net of returns.
            # Manual and service delivery can be recorded without stock moves.
            manual = (product.type == 'service' or
                      getattr(line, 'qty_delivered_method', '') == 'manual')
            actual = delivered.get(line.id, native if manual else 0.0)
            sales[product.id].append({
                'id': line.id, 'ordered': _normalized_quantity(line.product_uom_qty, uom, product.uom_id),
                'delivered': actual, 'so_native_delivered': native,
                'locked': line.order_id.locked,
            })

        costs = defaultdict(list)
        linked_ids = set()
        for source in self.line_ids:
            if source.product_id.id in products:
                costs[source.product_id.id].append(_account_values(source))
                if source.po_line_id:
                    linked_ids.add(source.po_line_id.id)

        purchases = defaultdict(list)
        po_lines = self.env['purchase.order.line'].search([
            ('company_id', '=', self.company_id.id), ('product_id', 'in', product_ids),
            ('order_id.state', 'in', ['purchase', 'done']), ('display_type', '=', False),
            ('analytic_distribution', 'in', [self.account_id.id]),
        ])
        for po in po_lines:
            values = _purchase_values(po, self.account_id, linked_ids)
            if values:
                purchases[po.product_id.id].append(values)

        @lru_cache(maxsize=None)
        def rate(pid):
            if products[pid].type != 'service':
                return self._report_latest_stock_rate(products[pid])
            return None

        result = {}
        for product_id, group in sales.items():
            result.update(allocate_product(
                group, purchases[product_id], costs[product_id],
                closed=closed, sar=self.currency_id.name == 'SAR', rounding=self.currency_id.rounding,
                stock_balance=_report_stock_balance, latest_rate=lambda pid=product_id: rate(pid),
            ))
        # Preserve order sequence across mixed products, including repeated variants.
        return [_line_values(i, line, result[line.id], line.id in delivered)
                for i, line in enumerate(lines, 1)]

    def _dvz_pdc_store_rows(self, rows, issue=False):
        # Only these transient companion fields are written. In particular the
        # parent product_line_ids, line_ids and export_file are never reused.
        self.write({
            'dvz_pdc_product_line_ids': [fields.Command.clear()] +
                                        [fields.Command.create(row) for row in rows],
            'dvz_pdc_display_count': len(rows),
            'dvz_pdc_issue': issue,
            'dvz_pdc_scope': self._dvz_pdc_scope_key(),
            'dvz_pdc_xlsx': False, 'dvz_pdc_xlsx_name': False,
        })

    def action_refresh(self):
        action = super().action_refresh()
        # The existing refresh and exports keep their own results even when a
        # newly included order-only item has inaccessible or inconsistent data.
        try:
            with self.env.cr.savepoint():
                rows = self._dvz_pdc_values()
                self._dvz_pdc_store_rows(rows, False if rows else _('No product lines in this selection.'))
        except AccessError:
            self._dvz_pdc_store_rows([], _('Access to source records is required to display All SO Lines.'))
        except (UserError, ValueError) as error:
            _logger.warning('All SO Lines could not load this selection: %s', error)
            self._dvz_pdc_store_rows([], str(error))
        return action

    def action_dvz_pdc_export_lines(self):
        self.ensure_one()
        self.check_access('read')
        if not self.dvz_pdc_ready or self.dvz_pdc_issue:
            raise UserError(self.dvz_pdc_issue or _('Refresh Costing for the selected project and sales order.'))
        if self.currency_id.name != 'SAR':
            raise UserError(_('The All SO Lines export requires a SAR company currency.'))
        rows = self.dvz_pdc_product_line_ids.sorted(key=lambda row: row.row_number)
        if not rows or len(rows) != self.dvz_pdc_display_count:
            raise UserError(_('Refresh Costing before exporting these lines.'))
        # Compare with the currently authorized SO set, independently of the
        # list pager. Never rebuild or export the parent workbook here.
        current = self.dvz_pdc_all_line_ids
        current.check_access('read')
        if set(current.ids) != set(rows.mapped('sale_line_id').ids) or len(current) != len(rows):
            raise UserError(_('Sales order lines changed. Refresh Costing before exporting.'))
        categories = dict(self.env['dvz.delivery.cost.product.line']._fields['category'].selection)
        template = self.dvz_pdc_template_id
        if template:
            content = render_selected_xlsx(rows, self.currency_id.name, categories, template._for_report(self))
        else:
            content = render_lines_xlsx(rows, self.currency_id.name, categories)
        self.write({'dvz_pdc_xlsx': base64.b64encode(content),
                    'dvz_pdc_xlsx_name': 'All_SO_Lines.xlsx'})
        return {
            'type': 'ir.actions.act_url', 'target': 'self',
            'url': '/web/content?model=%s&id=%s&field=dvz_pdc_xlsx&filename_field=dvz_pdc_xlsx_name&download=true'
                   % (self._name, self.id),
        }
