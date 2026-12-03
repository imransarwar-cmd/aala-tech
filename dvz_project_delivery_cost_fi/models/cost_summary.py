import base64
import io
from math import fsum

import xlsxwriter
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .cost_aggregation import aggregate_cost_rows, unique_cost_rows
from .extension import _header_account


_READ_ONLY_CONTEXT = {'create': False, 'edit': False, 'delete': False}


def _source_action(records, title=None):
    """Open exact linked records, never a product-based approximation."""
    records = records.exists()
    if not records:
        raise UserError(_('No linked source records were found.'))
    records.check_access('read')
    action = {
        'type': 'ir.actions.act_window',
        'name': title or (records.display_name if len(records) == 1 else _('Source Records')),
        'res_model': records._name, 'view_mode': 'form' if len(records) == 1 else 'list,form',
        'domain': [('id', 'in', records.ids)], 'context': dict(_READ_ONLY_CONTEXT),
        'target': 'current',
    }
    if len(records) == 1:
        action['res_id'] = records.id
    return action


def _line_uom(line):
    if line:
        for name in ('product_uom_id', 'product_uom', 'uom_id'):
            if name in line._fields and line[name]:
                return line[name]
    return False


def _normalized_quantity(quantity, source_uom, target_uom):
    """Convert without rounding; None denotes an unsafe conversion."""
    if not quantity:
        return 0.0
    if not source_uom or not target_uom:
        return None
    if source_uom == target_uom:
        return quantity
    if ('category_id' in source_uom._fields and 'category_id' in target_uom._fields
            and source_uom.category_id != target_uom.category_id):
        return None
    # Odoo 19 replaced categories with reference-unit trees. Its conversion
    # method itself accepts different roots, so explicitly reject hour/unit
    # and other unrelated dimensions before using their numeric factors.
    if 'relative_uom_id' in source_uom._fields and 'relative_uom_id' in target_uom._fields:
        def reference_root(unit):
            seen = set()
            while unit.relative_uom_id:
                if unit.id in seen:
                    return False
                seen.add(unit.id)
                unit = unit.relative_uom_id
            return unit.id
        source_root = reference_root(source_uom)
        if not source_root or source_root != reference_root(target_uom):
            return None
    try:
        return source_uom._compute_quantity(quantity, target_uom, round=False)
    except (UserError, ValueError):
        return None


def _delivery_flags(lines):
    by_wizard = {}
    for line in lines:
        wizard = line.wizard_id
        if wizard.id not in by_wizard:
            by_wizard[wizard.id] = set(wizard._completed_delivery_moves().mapped('product_id').ids)
        line.has_so_delivery_moves = bool(line.product_id and line.product_id.id in by_wizard[wizard.id])


class CostSummary(models.TransientModel):
    _name = 'dvz.delivery.cost.summary'
    _description = 'Analytic Project Cost Summary'

    name = fields.Char(compute='_compute_name')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    account_id = fields.Many2one('account.analytic.account', required=True, string='Analytic Account')
    currency_id = fields.Many2one(related='company_id.currency_id')
    sale_order_id = fields.Many2one(
        'sale.order', string='Sales Order Filter',
        help='Restricts delivery quantities to this confirmed project Sales Order. '
             'SO Products Only optionally filters accounting products. Financial project value '
             'and customer-invoice totals remain project-wide.',
    )
    order_ids = fields.Many2many('sale.order', readonly=True)
    invoice_ids = fields.Many2many('account.move', readonly=True)
    invoiced = fields.Monetary(readonly=True)
    outstanding = fields.Monetary(readonly=True)
    project_value = fields.Monetary(readonly=True)
    direct_cost = fields.Monetary(readonly=True)
    indirect_cost = fields.Monetary(readonly=True)
    total_cost = fields.Monetary(readonly=True)
    profit = fields.Monetary(readonly=True)
    margin = fields.Float(readonly=True)
    line_ids = fields.One2many('dvz.delivery.cost.summary.line', 'wizard_id', readonly=True)
    product_line_ids = fields.One2many('dvz.delivery.cost.product.line', 'wizard_id', readonly=True)
    product_count = fields.Integer(string='Products', readonly=True,
                                   help='Distinct products in included costs; no-product expense groups are excluded.')
    product_group_count = fields.Integer(string='Summary Rows', readonly=True)
    transaction_count = fields.Integer(string='Cost Source Entries', readonly=True,
                                       help='Unique posted expense analytic entries represented in Cost Details.')
    analytic_entry_count = fields.Integer(string='Analytic Transactions', readonly=True,
                                          help='All project-account analytic entries, including entries excluded from accounting cost.')
    delivery_line_count = fields.Integer(string='Delivery Costing Lines', readonly=True,
                                         help='Existing delivery-cost records in project/SO scope. Refresh creates no accounting or delivery records.')
    note = fields.Text(readonly=True)
    export_file = fields.Binary(readonly=True, attachment=False)
    export_name = fields.Char(readonly=True)
    so_products_only = fields.Boolean(
        string='SO Products Only', default=False,
        help='With an SO filter, include accounting allocations only for its products. '
             'This is a product filter, not reassignment of project accounting costs to that SO.',
    )

    @api.depends('account_id.name', 'sale_order_id.name')
    def _compute_name(self):
        for record in self:
            name = record.account_id.display_name or ''
            record.name = _('Project Costing - %s') % name if name else _('Project Costing')
            if record.sale_order_id:
                record.name += _(' / SO Filter: %s') % record.sale_order_id.name

    def _open_records(self, records, title):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': title, 'res_model': records._name,
            'view_mode': 'list,form', 'domain': [('id', 'in', records.ids)],
            'context': dict(_READ_ONLY_CONTEXT), 'target': 'current',
        }

    def action_orders(self):
        return self._open_records(self.order_ids, _('Sales Orders'))

    def action_invoices(self):
        return self._open_records(self.invoice_ids, _('Customer Invoices'))

    def action_purchases(self):
        return self._open_records(self.line_ids.mapped('purchase_id'), _('Purchase Orders'))

    def action_bills(self):
        bills = self.line_ids.mapped('move_id').filtered(lambda move: move.move_type in ('in_invoice', 'in_refund'))
        return self._open_records(bills, _('Vendor Bills'))

    def _analytic_domain(self):
        self.ensure_one()
        return [('account_id', '=', self.account_id.id), ('company_id', '=', self.company_id.id)]

    def _delivery_cost_domain(self):
        self.ensure_one()
        domain = [('analytic_account_id', '=', self.account_id.id), ('company_id', '=', self.company_id.id)]
        if self.sale_order_id:
            domain.append(('sale_order_id', '=', self.sale_order_id.id))
        return domain

    def action_delivery_costing(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('dvz_project_delivery_cost.delivery_action')
        action.update(domain=self._delivery_cost_domain(), context=dict(_READ_ONLY_CONTEXT), target='current')
        return action

    def action_analytic_entries(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Analytic Transactions'),
            'res_model': 'account.analytic.line', 'view_mode': 'list,form,pivot',
            'domain': self._analytic_domain(), 'context': dict(_READ_ONLY_CONTEXT), 'target': 'current',
        }

    def _scope_sale_lines(self, product=None):
        """Unique SO lines, including all confirmed project SOs without a filter."""
        self.ensure_one()
        orders = self.sale_order_id or self.order_ids
        lines = orders.mapped('order_line').filtered(
            lambda line: line.product_id and not line.display_type and not line.is_downpayment
            and line.company_id == self.company_id
        )
        return lines.filtered(lambda line: line.product_id == product) if product else lines

    def _completed_delivery_moves(self, product=None):
        self.ensure_one()
        sale_lines = self._scope_sale_lines(product)
        if not sale_lines:
            return self.env['stock.move']
        domain = [
            ('sale_line_id', 'in', sale_lines.ids), ('company_id', '=', self.company_id.id),
            ('state', '=', 'done'), ('picking_id', '!=', False),
            ('location_dest_id.usage', '=', 'customer'),
        ]
        if product:
            domain.append(('product_id', '=', product.id))
        return self.env['stock.move'].search(domain)

    def _open_product_delivery_moves(self, product):
        self.ensure_one()
        moves = self._completed_delivery_moves(product) if product else self.env['stock.move']
        if not moves:
            raise UserError(_('No completed customer-delivery stock moves were found for this product in the selected project/Sales Order scope.'))
        # Preserve the completed outbound drilldown; qty_delivered is Odoo's net
        # delivered quantity and can additionally reflect customer returns.
        return self._open_records(moves, _('SO Delivered Lines: %s') % product.display_name)

    def _build_product_lines(self):
        self.ensure_one()
        snapshots = []
        for line in self.line_ids:
            target_uom = line.product_id.uom_id if line.product_id else line.uom_id
            quantity = _normalized_quantity(line.quantity, line.uom_id, target_uom)
            snapshots.append({
                'source_id': line.analytic_line_id.id, 'line_id': line.id,
                'journal_item_id': line.journal_item_id.id,
                'product_id': line.product_id.id, 'product_name': line.product_name,
                'product_code': line.dvz_product_code, 'expense_account_id': line.expense_account_id.id,
                'uom_id': target_uom.id if target_uom else False,
                'amount': line.amount, 'quantity': quantity, 'category': line.category,
                'po_line_id': line.po_line_id.id, 'purchase_id': line.purchase_id.id,
                'move_id': line.move_id.id, 'partner_id': line.partner_id.id,
                'date': line.date, 'description': line.description,
                'quantity_warning': _('Missing or incompatible accounting UoM; inspect the exact source row.') if quantity is None else '',
            })
        sale_snapshots = []
        for line in self._scope_sale_lines():
            quantity = _normalized_quantity(line.qty_delivered, _line_uom(line), line.product_id.uom_id)
            sale_snapshots.append({
                'id': line.id, 'product_id': line.product_id.id, 'so_delivered_qty': quantity,
                'quantity_warning': _('An SO delivery UoM could not be converted to the product UoM.') if quantity is None else '',
            })
        purchase_snapshots = []
        for line in self.line_ids.mapped('po_line_id'):
            ordered = _normalized_quantity(line.product_qty, _line_uom(line), line.product_id.uom_id)
            received = _normalized_quantity(line.qty_received, _line_uom(line), line.product_id.uom_id)
            purchase_snapshots.append({
                'id': line.id, 'product_id': line.product_id.id,
                'po_ordered_qty': ordered, 'po_received_qty': received,
                'quantity_warning': _('A PO UoM could not be converted to the product UoM.') if ordered is None or received is None else '',
            })
        grouped = aggregate_cost_rows(snapshots, sale_snapshots, purchase_snapshots)
        commands = []
        scalar_fields = (
            'row_number', 'product_id', 'product_name', 'expense_account_id', 'uom_id',
            'category', 'date', 'description', 'amount', 'direct_cost', 'indirect_cost',
            'quantity', 'unit_cost', 'accounting_quantity_valid', 'unit_cost_available', 'so_delivered_qty',
            'so_quantity_valid', 'po_ordered_qty', 'po_ordered_quantity_valid',
            'po_received_qty', 'po_received_quantity_valid', 'quantity_warning',
        )
        for group in grouped:
            values = {key: group[key] for key in scalar_fields}
            for key in ('source_line_ids', 'purchase_ids', 'move_ids', 'partner_ids'):
                values[key] = [fields.Command.set(group[key])]
            commands.append(fields.Command.create(values))
        self.write({
            'product_line_ids': [fields.Command.clear()] + commands,
            'product_count': len({group['product_id'] for group in grouped if group['product_id']}),
            'product_group_count': len(grouped),
        })

    def action_refresh(self):
        self.ensure_one()
        if self.company_id not in self.env.companies or (self.account_id.company_id and self.account_id.company_id != self.company_id):
            raise UserError(_('Select an analytic account in an allowed company.'))
        orders = self.env['sale.order'].search([
            ('company_id', '=', self.company_id.id), ('state', '=', 'sale'),
        ]).filtered(lambda order: _header_account(order) == self.account_id)
        if self.sale_order_id and self.sale_order_id not in orders:
            raise UserError(_('The Sales Order filter must be a confirmed order for this company and project analytic account.'))
        invoices = orders.mapped('invoice_ids').filtered(
            lambda move: move.state == 'posted' and move.move_type in ('out_invoice', 'out_refund')
        )
        invoiced = fsum(move.currency_id._convert(
            move.amount_untaxed * (-1 if move.move_type == 'out_refund' else 1),
            self.currency_id, self.company_id, move.invoice_date or move.date,
        ) for move in invoices)
        outstanding = fsum(move.currency_id._convert(
            move.amount_residual * (-1 if move.move_type == 'out_refund' else 1),
            self.currency_id, self.company_id, move.invoice_date or move.date,
        ) for move in invoices)
        value = fsum(order.currency_id._convert(
            order.amount_untaxed, self.currency_id, self.company_id, fields.Date.to_date(order.date_order),
        ) for order in orders)
        analytic_lines = self.env['account.analytic.line'].search(self._analytic_domain(), order='date desc, id desc')
        snapshots = []
        skipped = excluded_products = 0
        so_product_ids = set(self.sale_order_id.order_line.filtered(
            lambda line: line.product_id and not line.display_type and not line.is_downpayment
        ).mapped('product_id').ids) if self.sale_order_id else set()
        for line in analytic_lines:
            journal_item = line.move_line_id if 'move_line_id' in line._fields else False
            if (not journal_item or journal_item.move_id.state != 'posted'
                    or journal_item.account_id.account_type not in ('expense', 'expense_direct_cost', 'expense_depreciation')):
                skipped += 1
                continue
            if self.so_products_only and self.sale_order_id and journal_item.product_id.id not in so_product_ids:
                excluded_products += 1
                continue
            move = journal_item.move_id
            po_line = journal_item.purchase_line_id if 'purchase_line_id' in journal_item._fields else False
            po_line = po_line if po_line and po_line.product_id == journal_item.product_id else False
            purchase = po_line.order_id if po_line else False
            direct = bool(purchase) or journal_item.account_id.account_type == 'expense_direct_cost'
            # Accounting remains authoritative for allocation, currency and sign.
            amount = -line.amount
            quantity = line.unit_amount
            snapshots.append({
                'source_id': line.id, 'date': line.date, 'description': line.name,
                'category': 'direct' if direct else 'indirect',
                'partner_id': move.partner_id.id, 'purchase_id': purchase.id if purchase else False,
                'move_id': move.id, 'journal_item_id': journal_item.id,
                'expense_account_id': journal_item.account_id.id,
                'analytic_line_id': line.id, 'amount': amount, 'quantity': quantity,
                'unit_cost': amount / quantity if quantity else 0.0,
                'product_id': journal_item.product_id.id,
                'uom_id': line.product_uom_id.id if 'product_uom_id' in line._fields else False,
                'payment_status': move.payment_state if move.move_type in ('in_invoice', 'in_refund') else '',
                'po_line_id': po_line.id if po_line else False,
            })
        snapshots = unique_cost_rows(snapshots)
        direct_cost = fsum(line['amount'] for line in snapshots if line['category'] == 'direct')
        indirect_cost = fsum(line['amount'] for line in snapshots if line['category'] == 'indirect')
        commands = []
        for number, snapshot in enumerate(snapshots, 1):
            values = {key: value for key, value in snapshot.items() if key != 'source_id'}
            values['row_number'] = number
            commands.append(fields.Command.create(values))
        note = _(
            'Posted expense-account analytic allocations only, in company currency. '
            '%s other analytic entries excluded. PO commitments, unallocated inventory valuation '
            'and non-accounting timesheets are not included. Product Summary groups existing '
            'cost entries; separate bills, credits and allocations remain in Cost Details. '
            'Allocated unit cost = signed allocated cost / accounting quantity; it is not the '
            'supplier unit price and is not based on SO delivered quantity. SO/PO quantities '
            'are counted once per original order line in Product Summary. Cost Details repeats '
            'those context quantities, so do not total them there. Project value and customer '
            'invoices cover all confirmed project Sales Orders; project value is not recognized revenue.'
        ) % skipped
        if self.sale_order_id:
            note += _(' Delivery quantities are filtered to %s.') % self.sale_order_id.name
        if self.so_products_only and self.sale_order_id:
            note += _(' %s other-product accounting entries excluded by SO Products Only. Displayed costs are product-filtered project allocations, not costs traced exclusively to that SO.') % excluded_products
        self.write({
            'order_ids': [fields.Command.set(orders.ids)], 'invoice_ids': [fields.Command.set(invoices.ids)],
            'invoiced': invoiced, 'outstanding': outstanding,
            'product_line_ids': [fields.Command.clear()], 'line_ids': [fields.Command.clear()] + commands,
            'project_value': value, 'direct_cost': direct_cost, 'indirect_cost': indirect_cost,
            'total_cost': direct_cost + indirect_cost, 'profit': value - direct_cost - indirect_cost,
            'margin': (value - direct_cost - indirect_cost) / value * 100 if value else 0.0,
            'transaction_count': len(snapshots), 'analytic_entry_count': len(analytic_lines),
            'delivery_line_count': self.env['dvz.project.delivery.cost.line'].search_count(self._delivery_cost_domain()),
            'note': note, 'export_file': False, 'export_name': False,
        })
        self._build_product_lines()
        return {
            'type': 'ir.actions.act_window', 'name': self.name, 'res_model': self._name,
            'res_id': self.id, 'view_mode': 'form', 'target': 'current',
        }

    def action_export(self):
        self.ensure_one()
        self.action_refresh()
        stream = io.BytesIO()
        book = xlsxwriter.Workbook(stream, {
            'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False,
        })
        head = book.add_format({'bold': True, 'bg_color': '#17365D', 'font_color': 'white', 'text_wrap': True})
        money = book.add_format({'num_format': '#,##0.00;[Red](#,##0.00)'})
        qty_format = book.add_format({'num_format': '#,##0.####;[Red](#,##0.####)'})
        total_format = book.add_format({'bold': True, 'top': 1, 'num_format': '#,##0.00;[Red](#,##0.00)'})
        products = book.add_worksheet('Product Summary')
        products.activate()
        products.freeze_panes(1, 0)
        products.set_column(0, 0, 7)
        products.set_column(1, 23, 20)
        products.set_column(5, 5, 34)
        products.set_column(21, 21, 55)
        for column in (1, 3, 4):
            products.set_column(column, column, 24 if column != 3 else 45, None, {'hidden': True})
        product_headers = [
            'No.', 'Latest Date', 'Category', 'Description', 'Product Code', 'Product',
            'Expense Account (no product)', 'SO Delivered Qty', 'PO Ordered Qty',
            'PO Received Qty', 'UoM', 'Accounting Qty', 'Allocated unit cost',
            'Allocated cost', 'Direct cost', 'Indirect cost', 'Suppliers', 'POs',
            'Bills / Journals', 'Source entries', 'Analytic source IDs', 'Quantity notes',
            'PO line IDs', 'Journal item IDs',
        ]
        products.write_row(0, 0, product_headers, head)
        products.set_row(0, 32)
        categories = dict(self.env['dvz.delivery.cost.product.line']._fields['category'].selection)
        for index, line in enumerate(self.product_line_ids, 1):
            values = [
                line.row_number, str(line.date or ''), categories.get(line.category, ''),
                line.description or '', line.dvz_product_code or '', line.product_name or '',
                line.expense_account_id.display_name or '', line.so_delivered_qty,
                line.po_ordered_qty, line.po_received_qty, line.uom_id.name or '', line.quantity,
                line.unit_cost, line.amount, line.direct_cost, line.indirect_cost,
                ', '.join(line.partner_ids.mapped('display_name')),
                ', '.join(line.purchase_ids.mapped('name')), ', '.join(line.move_ids.mapped('name')),
                line.source_count, ', '.join(map(str, line.source_line_ids.mapped('analytic_line_id').ids)),
                line.quantity_warning or '', ', '.join(map(str, line.source_line_ids.mapped('po_line_id').ids)),
                ', '.join(map(str, line.source_line_ids.mapped('journal_item_id').ids)),
            ]
            products.write_row(index, 0, values)
            for column in (7, 8, 9, 11):
                products.write_number(index, column, values[column], qty_format)
            for column in (12, 13, 14, 15):
                products.write_number(index, column, values[column], money)
            if not line.accounting_quantity_valid:
                products.write_blank(index, 11, None, qty_format)
            if not line.unit_cost_available:
                products.write_blank(index, 12, None, money)
            for column, valid in ((7, line.so_quantity_valid), (8, line.po_ordered_quantity_valid),
                                  (9, line.po_received_quantity_valid)):
                if not valid:
                    products.write_blank(index, column, None, qty_format)
        products.autofilter(0, 0, len(self.product_line_ids), len(product_headers) - 1)
        total_row = len(self.product_line_ids) + 1
        products.write(total_row, 5, 'Total', total_format)
        for column, value in ((13, self.total_cost), (14, self.direct_cost), (15, self.indirect_cost)):
            products.write_number(total_row, column, value, total_format)
        products.write(total_row + 2, 5, 'Currency: %s. Hidden date, description and code columns can be unhidden in Excel.' % self.currency_id.name)
        products.write(total_row + 3, 5, 'Allocated unit cost uses accounting quantity, not SO delivered quantity. Full signed postings are retained in Cost Details.')
        detail = book.add_worksheet('Cost Details')
        detail.freeze_panes(1, 0)
        detail.set_column(0, 0, 7)
        detail.set_column(1, 24, 20)
        detail.set_column(6, 6, 34)
        for column in (1, 3, 5, 7):
            detail.set_column(column, column, 26 if column not in (3, 7) else 45, None, {'hidden': True})
        detail_headers = [
            'No.', 'Date', 'Category', 'Description', 'Supplier', 'Product Code', 'Product',
            'Product Description', 'SO Delivered Qty', 'SO Qty UoM', 'PO Ordered Qty',
            'PO Received Qty', 'PO Qty UoM', 'Analytic Qty', 'Analytic UoM',
            'Allocated unit cost', 'PO', 'PO line ID', 'Cost Source', 'Bill / Journal',
            'Journal item ID', 'Analytic source ID', 'Expense Account', 'Payment status', 'Allocated cost',
        ]
        detail.write_row(0, 0, detail_headers, head)
        detail.set_row(0, 32)
        detail_categories = dict(self.env['dvz.delivery.cost.summary.line']._fields['category'].selection)
        sources = dict(self.env['dvz.delivery.cost.summary.line']._fields['cost_source'].selection)
        for index, line in enumerate(self.line_ids, 1):
            values = [
                line.row_number, str(line.date or ''), detail_categories.get(line.category, ''),
                line.description or '', line.partner_id.display_name or '', line.dvz_product_code or '',
                line.product_name or '', line.dvz_product_description or '', line.so_delivered_qty,
                line.so_uom_id.name or '', line.po_ordered_qty, line.po_received_qty,
                line.po_uom_id.name or '', line.quantity, line.uom_id.name or '', line.unit_cost,
                line.purchase_id.name or '', line.po_line_id.id or '', sources.get(line.cost_source, ''),
                line.move_id.name or '', line.journal_item_id.id or '', line.analytic_line_id.id or '',
                line.expense_account_id.display_name or '', line.payment_status or '', line.amount,
            ]
            detail.write_row(index, 0, values)
            for column in (8, 10, 11, 13):
                detail.write_number(index, column, values[column], qty_format)
            for column in (15, 24):
                detail.write_number(index, column, values[column], money)
        detail.autofilter(0, 0, len(self.line_ids), len(detail_headers) - 1)
        detail.write(len(self.line_ids) + 1, 6, 'Total', total_format)
        detail.write_number(len(self.line_ids) + 1, 24, self.total_cost, total_format)
        summary = book.add_worksheet('Summary')
        summary.set_column(0, 0, 35)
        summary.set_column(1, 1, 95)
        summary.write_row(0, 0, ['Project Costing', self.name], head)
        metrics = [
            ('Currency', self.currency_id.name), ('Project contract value', self.project_value),
            ('Direct cost', self.direct_cost), ('Indirect cost', self.indirect_cost),
            ('Total cost', self.total_cost), ('Contract value less displayed cost', self.profit),
            ('Margin %', self.margin), ('Project posted invoices excl VAT', self.invoiced),
            ('Project outstanding incl VAT', self.outstanding), ('Products', self.product_count),
            ('Summary rows (including no-product expenses)', self.product_group_count),
            ('Included cost source entries', self.transaction_count),
            ('SO filter', self.sale_order_id.name or 'All confirmed project SOs'), ('Scope', self.note),
        ]
        for index, (label, value) in enumerate(metrics, 1):
            summary.write(index, 0, label)
            summary.write(index, 1, value, money if isinstance(value, (int, float)) else None)
        invoices = book.add_worksheet('Customer Invoices')
        invoices.set_column(0, 4, 24)
        invoices.write_row(0, 0, ['Invoice', 'Date', 'Currency', 'Untaxed (signed)', 'Residual (signed)'], head)
        for index, move in enumerate(self.invoice_ids, 1):
            sign = -1 if move.move_type == 'out_refund' else 1
            invoices.write_row(index, 0, [move.name, str(move.invoice_date or ''), move.currency_id.name])
            invoices.write_number(index, 3, sign * move.amount_untaxed, money)
            invoices.write_number(index, 4, sign * move.amount_residual, money)
        book.close()
        self.write({'export_file': base64.b64encode(stream.getvalue()), 'export_name': 'Project_Costing.xlsx'})
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content?model=%s&id=%s&field=export_file&filename_field=export_name&download=true' % (self._name, self.id),
            'target': 'self',
        }


class CostSummaryLine(models.TransientModel):
    _name = 'dvz.delivery.cost.summary.line'
    _description = 'Analytic Cost Detail'
    _order = 'row_number, id'

    wizard_id = fields.Many2one('dvz.delivery.cost.summary', required=True, ondelete='cascade')
    row_number = fields.Integer(string='No.', readonly=True)
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    date = fields.Date()
    description = fields.Char()
    category = fields.Selection([('direct', 'Direct Cost'), ('indirect', 'Indirect Cost')])
    partner_id = fields.Many2one('res.partner')
    purchase_id = fields.Many2one('purchase.order')
    po_line_id = fields.Many2one('purchase.order.line', readonly=True, string='Matched PO Line',
                               help='Exact PO line linked to the posted journal item, with the same product.')
    po_ordered_qty = fields.Float(string='PO Ordered Qty', compute='_compute_po_quantity', readonly=True,
                                  digits='Product Unit of Measure', help='Matched PO quantity in PO Qty UoM. Repeats across accounting rows; do not sum it here.')
    po_received_qty = fields.Float(string='PO Received Qty', compute='_compute_po_quantity', readonly=True,
                                   digits='Product Unit of Measure', help='Received quantity of the exact PO line, in PO Qty UoM.')
    po_uom_id = fields.Many2one('uom.uom', string='PO Qty UoM', compute='_compute_po_quantity')
    cost_source = fields.Selection([('po', 'PO-linked Bill'), ('analytic', 'Analytic / Other')],
                                   string='Cost Source', compute='_compute_po_quantity', readonly=True)
    move_id = fields.Many2one('account.move')
    journal_item_id = fields.Many2one('account.move.line', string='Journal Item', readonly=True)
    analytic_line_id = fields.Many2one('account.analytic.line', readonly=True)
    expense_account_id = fields.Many2one('account.account', string='Expense Account', readonly=True)
    amount = fields.Monetary()
    payment_status = fields.Char()
    quantity = fields.Float(string='Analytic Quantity', digits='Product Unit of Measure')
    so_delivered_qty = fields.Float(
        string='SO Delivered Qty', compute='_compute_so_delivered_qty', digits='Product Unit of Measure', readonly=True,
        help='Odoo delivered quantity in SO Qty UoM across unique scope SO lines, including the effect '
             'of returns reflected by Odoo. Repeats across accounting rows; do not sum it here.',
    )
    so_uom_id = fields.Many2one('uom.uom', string='SO Qty UoM', compute='_compute_so_delivered_qty')
    so_quantity_warning = fields.Char(compute='_compute_so_delivered_qty')
    unit_cost = fields.Monetary(string='Allocated unit cost',
                                help='Signed allocated accounting cost divided by original analytic quantity, not SO delivered quantity or supplier unit price.')
    product_id = fields.Many2one('product.product')
    product_name = fields.Char(string='Product', compute='_compute_product_name')
    dvz_product_code = fields.Char(string='Product Code', related='product_id.default_code', readonly=True)
    dvz_product_description = fields.Char(string='Product Description', related='product_id.name', readonly=True)
    uom_id = fields.Many2one('uom.uom', string='Analytic UoM')
    has_so_delivery_moves = fields.Boolean(string='Has Delivery Lines', compute='_compute_has_so_delivery_moves')

    @api.depends('product_id.name', 'expense_account_id.name')
    def _compute_product_name(self):
        for line in self:
            line.product_name = line.product_id.name or (_('No product - %s') % line.expense_account_id.display_name if line.expense_account_id else _('No product'))

    @api.depends('po_line_id', 'po_line_id.product_qty', 'po_line_id.qty_received')
    def _compute_po_quantity(self):
        for line in self:
            po_line = line.po_line_id
            line.po_ordered_qty = po_line.product_qty if po_line else 0.0
            line.po_received_qty = po_line.qty_received if po_line else 0.0
            line.po_uom_id = _line_uom(po_line)
            line.cost_source = 'po' if po_line else 'analytic'

    @api.depends('wizard_id.sale_order_id', 'wizard_id.order_ids', 'product_id')
    def _compute_so_delivered_qty(self):
        for line in self:
            line.so_uom_id = line.product_id.uom_id if line.product_id else False
            sources = line.wizard_id._scope_sale_lines(line.product_id) if line.product_id else self.env['sale.order.line']
            quantities = [_normalized_quantity(source.qty_delivered, _line_uom(source), line.so_uom_id) for source in sources]
            invalid = any(quantity is None for quantity in quantities)
            line.so_delivered_qty = 0.0 if invalid else fsum(quantities)
            line.so_quantity_warning = _('A Sales Order UoM cannot be converted to the product UoM.') if invalid else False

    def _dvz_so_completed_delivery_moves(self):
        self.ensure_one()
        return self.wizard_id._completed_delivery_moves(self.product_id) if self.product_id else self.env['stock.move']

    @api.depends('wizard_id.sale_order_id', 'wizard_id.order_ids', 'product_id')
    def _compute_has_so_delivery_moves(self):
        _delivery_flags(self)

    def action_open_so_delivered_moves(self):
        self.ensure_one()
        return self.wizard_id._open_product_delivery_moves(self.product_id)

    def action_open_purchase(self):
        self.ensure_one()
        return _source_action(self.purchase_id)

    def action_open_purchase_line(self):
        self.ensure_one()
        return _source_action(self.po_line_id, _('Exact Purchase Order Line'))

    def action_open_bill(self):
        self.ensure_one()
        return _source_action(self.move_id)

    def action_open_analytic_line(self):
        self.ensure_one()
        return _source_action(self.analytic_line_id, _('Exact Analytic Entry'))

    def action_open_journal_item(self):
        self.ensure_one()
        return _source_action(self.journal_item_id, _('Exact Journal Item'))

    def _open_source(self, record):
        return _source_action(record)


class CostProductLine(models.TransientModel):
    _name = 'dvz.delivery.cost.product.line'
    _description = 'Consolidated Product Accounting Cost'
    _order = 'row_number, id'

    wizard_id = fields.Many2one('dvz.delivery.cost.summary', required=True, ondelete='cascade')
    row_number = fields.Integer(string='No.', readonly=True)
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    date = fields.Date(string='Latest Date', readonly=True)
    description = fields.Text(readonly=True)
    category = fields.Selection([('direct', 'Direct Cost'), ('indirect', 'Indirect Cost'), ('mixed', 'Direct + Indirect')], readonly=True)
    product_id = fields.Many2one('product.product', readonly=True)
    product_name = fields.Char(string='Product', readonly=True)
    dvz_product_code = fields.Char(string='Product Code', related='product_id.default_code', readonly=True)
    dvz_product_description = fields.Char(string='Product Description', related='product_id.name', readonly=True)
    expense_account_id = fields.Many2one('account.account', readonly=True, string='Expense Account (no product)')
    uom_id = fields.Many2one('uom.uom', readonly=True)
    so_delivered_qty = fields.Float(string='SO Delivered Qty', readonly=True, digits='Product Unit of Measure',
                                    help='Unique scope SO line quantities in product UoM. Accounting row count does not multiply this quantity.')
    so_quantity_valid = fields.Boolean(readonly=True)
    po_ordered_qty = fields.Float(string='PO Ordered Qty', readonly=True, digits='Product Unit of Measure',
                                  help='Unique PO lines actually linked to included accounting sources, normalized to product UoM. Unbilled/unlinked POs are not included.')
    po_ordered_quantity_valid = fields.Boolean(readonly=True)
    po_received_qty = fields.Float(string='PO Received Qty', readonly=True, digits='Product Unit of Measure')
    po_received_quantity_valid = fields.Boolean(readonly=True)
    quantity = fields.Float(string='Accounting Qty', readonly=True, digits='Product Unit of Measure')
    accounting_quantity_valid = fields.Boolean(readonly=True)
    unit_cost_available = fields.Boolean(readonly=True)
    quantity_warning = fields.Text(string='Quantity Notes', readonly=True)
    unit_cost = fields.Monetary(string='Allocated unit cost', readonly=True,
                                help='Signed allocated cost / normalized signed accounting quantity. Not supplier price or valuation of SO delivered quantity.')
    amount = fields.Monetary(string='Allocated cost', readonly=True)
    direct_cost = fields.Monetary(readonly=True)
    indirect_cost = fields.Monetary(readonly=True)
    source_line_ids = fields.Many2many(
        'dvz.delivery.cost.summary.line', 'dvz_cost_product_detail_rel', 'product_line_id', 'detail_line_id', readonly=True,
    )
    purchase_ids = fields.Many2many('purchase.order', 'dvz_cost_product_po_rel', 'product_line_id', 'purchase_id', readonly=True)
    move_ids = fields.Many2many('account.move', 'dvz_cost_product_move_rel', 'product_line_id', 'move_id', readonly=True)
    partner_ids = fields.Many2many('res.partner', 'dvz_cost_product_partner_rel', 'product_line_id', 'partner_id', readonly=True)
    source_count = fields.Integer(string='Cost Entries', compute='_compute_source_counts')
    purchase_line_count = fields.Integer(string='PO Lines', compute='_compute_source_counts')
    analytic_line_count = fields.Integer(string='Analytic Entries', compute='_compute_source_counts')
    has_so_delivery_moves = fields.Boolean(string='Has Delivery Lines', compute='_compute_has_so_delivery_moves')

    @api.depends('source_line_ids', 'source_line_ids.po_line_id', 'source_line_ids.analytic_line_id')
    def _compute_source_counts(self):
        for line in self:
            line.source_count = len(line.source_line_ids)
            line.purchase_line_count = len(line.source_line_ids.mapped('po_line_id'))
            line.analytic_line_count = len(line.source_line_ids.mapped('analytic_line_id'))

    @api.depends('wizard_id.sale_order_id', 'wizard_id.order_ids', 'product_id')
    def _compute_has_so_delivery_moves(self):
        _delivery_flags(self)

    def action_open_sources(self):
        self.ensure_one()
        return _source_action(self.source_line_ids, _('Cost Source Entries'))

    def action_open_purchase_lines(self):
        self.ensure_one()
        return _source_action(self.source_line_ids.mapped('po_line_id'), _('Exact Purchase Order Lines'))

    def action_open_analytic_lines(self):
        self.ensure_one()
        return _source_action(self.source_line_ids.mapped('analytic_line_id'), _('Exact Analytic Entries'))

    def action_open_purchases(self):
        self.ensure_one()
        return _source_action(self.purchase_ids, _('Purchase Orders'))

    def action_open_bills(self):
        self.ensure_one()
        return _source_action(self.move_ids, _('Bills / Journals'))

    def action_open_so_delivered_moves(self):
        self.ensure_one()
        return self.wizard_id._open_product_delivery_moves(self.product_id)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_dvz_actual_cost_summary(self):
        self.ensure_one()
        account = _header_account(self)
        if not account:
            raise UserError(_('Select an Analytic Account under Other Info first.'))
        wizard = self.env['dvz.delivery.cost.summary'].create({
            'account_id': account.id, 'company_id': self.company_id.id,
            'sale_order_id': self.id, 'so_products_only': True,
        })
        return wizard.action_refresh()
