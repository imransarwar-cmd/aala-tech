import base64
import io
from math import fsum

import xlsxwriter
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError

from .cost_aggregation import aggregate_cost_rows, project_distribution_percent, quantity_rate_amount, unique_cost_rows
from .extension import _header_account
from .sale_descriptions import SaleDescriptions


_READ_ONLY_CONTEXT = {'create': False, 'edit': False, 'delete': False}

# Fixed SAR conversion rates supplied in the Product Summary workbook.
_REPORT_SAR_RATES = {'SAR': 1.0, 'USD': 3.75, 'EUR': 4.05, 'AED': 1.02, 'GBP': 4.75}


def _currency_label(code):
    """Display the Saudi riyal as SR without changing its ISO code or FX key."""
    return 'SR' if code == 'SAR' else (code or '')


def _report_stock_balance(purchased, delivered, closed):
    """Signed report balance: used stock now, excess only after SO lock."""
    if purchased is None or delivered is None:
        return None
    balance = purchased - delivered
    return balance if balance < 0 or closed else 0.0


def _report_rate(amount, quantity, currency):
    factor = _REPORT_SAR_RATES.get(currency)
    if factor is None or quantity is None or quantity <= 0:
        return None
    return amount * factor / quantity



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


def _po_project_percent(po_line, account):
    if not po_line or not account:
        return 0.0
    try:
        return project_distribution_percent(po_line.analytic_distribution, account.id)
    except ValueError as error:
        raise UserError(_(
            'Cannot calculate project quantities for PO line %s: %s'
        ) % (po_line.display_name, str(error))) from error


def _other_expense_reason(product, project_product_ids):
    """Classify a posted expense using the whole project's SO product context."""
    if not product:
        return 'no_product'
    if product.type == 'service':
        return 'service'
    if product.id not in project_product_ids:
        return 'other_product'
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
    currency_label = fields.Char(compute='_compute_currency_label')
    project_po_cost = fields.Monetary(string='Project PO Cost', currency_field='currency_id',
                                      compute='_compute_document_counts', readonly=True,
                                      help='Sum of project shares of linked purchase lines after discounts, excluding VAT.')
    sale_order_id = fields.Many2one(
        'sale.order', string='SO Delivery Scope',
        help='Restricts delivery quantities to this confirmed project Sales Order. '
             'All posted project expense allocations, project value and customer-invoice '
             'totals remain project-wide.',
    )
    order_ids = fields.Many2many('sale.order', readonly=True)
    invoice_ids = fields.Many2many('account.move', readonly=True)
    sale_order_count = fields.Integer(string='Sales Orders', compute='_compute_document_counts', readonly=True,
                                      help='Unique Sales Orders opened by the Sales Orders dashboard link.')
    purchase_order_count = fields.Integer(string='Purchase Orders', compute='_compute_document_counts', readonly=True,
                                          help='Linked purchase orders with at least one line allocated to the selected analytic account.')
    vendor_bill_count = fields.Integer(string='Vendor Bills', compute='_compute_document_counts', readonly=True,
                                       help='Unique linked vendor bills and vendor credit notes opened by Vendor Bills.')
    customer_invoice_count = fields.Integer(string='Customer Invoices', compute='_compute_document_counts', readonly=True,
                                            help='Unique project customer invoices and credit notes opened by Customer Invoices.')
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
    other_expense_count = fields.Integer(string='Other Expense Entries', compute='_compute_other_expense_totals', readonly=True,
                                         help='Included posted analytic expense entries for service products, no-product costs, or products outside all confirmed project SOs.')
    other_expense_total = fields.Monetary(string='Other Expenses', compute='_compute_other_expense_totals', readonly=True,
                                         help='Signed subset already included in Total Cost. Do not add this amount to Total Cost again.')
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
        help='Legacy compatibility field. It no longer excludes accounting allocations: '
             'all eligible posted expenses for the project analytic account are included.',
    )

    @api.depends('currency_id.name')
    def _compute_currency_label(self):
        for wizard in self:
            wizard.currency_label = _currency_label(wizard.currency_id.name)

    @api.depends('account_id.name', 'sale_order_id.name')
    def _compute_name(self):
        for record in self:
            name = record.account_id.display_name or ''
            record.name = _('Project Costing - %s') % name if name else _('Project Costing')
            if record.sale_order_id:
                record.name += _(' / Delivery SO: %s') % record.sale_order_id.name

    @api.depends('order_ids', 'invoice_ids', 'line_ids.purchase_id', 'line_ids.move_id',
                 'account_id', 'company_id', 'line_ids.purchase_id.order_line.analytic_distribution',
                 'line_ids.purchase_id.order_line.display_type', 'line_ids.purchase_id.order_line.price_subtotal',
                 'line_ids.purchase_id.currency_id', 'line_ids.purchase_id.date_order', 'currency_id',
                 'line_ids.move_id.move_type')
    def _compute_document_counts(self):
        for record in self:
            record.sale_order_count = len(set(record.order_ids.ids))
            allocated = record._project_purchase_lines()
            record.purchase_order_count = len({line.order_id.id for line, percent, cost in allocated})
            record.project_po_cost = fsum(cost for line, percent, cost in allocated)
            bills = record.line_ids.mapped('move_id').filtered(
                lambda move: move.move_type in ('in_invoice', 'in_refund')
            )
            record.vendor_bill_count = len(set(bills.ids))
            record.customer_invoice_count = len(set(record.invoice_ids.ids))

    def _other_expense_lines(self):
        self.ensure_one()
        # action_refresh already guarantees one detail row per analytic source.
        return self.line_ids.filtered(lambda line: line.is_other_expense)

    @api.depends('line_ids.is_other_expense', 'line_ids.amount', 'line_ids.analytic_line_id')
    def _compute_other_expense_totals(self):
        for record in self:
            lines = record._other_expense_lines()
            record.other_expense_count = len(lines)
            record.other_expense_total = fsum(lines.mapped('amount'))

    def action_other_expenses(self):
        self.ensure_one()
        action = self._open_records(self._other_expense_lines(), _('Other Expenses'))
        action['views'] = [
            (self.env.ref('dvz_project_delivery_cost.actual_cost_other_expense_list').id, 'list'),
            (self.env.ref('dvz_project_delivery_cost.actual_cost_source_form').id, 'form'),
        ]
        return action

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

    def _project_purchase_lines(self):
        """Keep the tile's linked orders, then select allocated PO lines once per ID."""
        self.ensure_one()
        order_ids = set(self.line_ids.mapped('purchase_id').ids)
        # Some COGS postings omit product_id. An explicit bill-to-PO link is
        # still usable for this tile, without changing the accounting snapshot.
        for detail in self.line_ids:
            if not detail.purchase_id and not detail.product_id:
                journal = detail.journal_item_id
                if journal and 'purchase_line_id' in journal._fields and journal.purchase_line_id:
                    order_ids.add(journal.purchase_line_id.order_id.id)
        if not order_ids or not self.account_id or not self.company_id:
            return []
        lines = self.env['purchase.order.line'].search([
            ('order_id', 'in', sorted(order_ids)), ('company_id', '=', self.company_id.id),
            ('display_type', '=', False), ('analytic_distribution', 'in', [self.account_id.id]),
        ], order='order_id, sequence, id')
        result = []
        for line in lines:
            percent = _po_project_percent(line, self.account_id)
            if percent <= 0:
                continue
            order = line.order_id
            currency = order.currency_id
            amount = line.price_subtotal * (percent / 100.0)
            # Use Product Summary's fixed SR rates where configured. Never
            # total amounts in different currencies as if they were identical.
            if currency != self.currency_id:
                if self.currency_id.name == 'SAR' and currency.name in _REPORT_SAR_RATES:
                    amount *= _REPORT_SAR_RATES[currency.name]
                else:
                    amount = currency._convert(amount, self.currency_id, self.company_id,
                                               fields.Date.to_date(order.date_order), round=False)
            result.append((line, percent, self.currency_id.round(amount)))
        return result

    def action_purchases(self):
        """The button and its read-only list share the same allocated amounts."""
        self.ensure_one()
        values = []
        descriptions = SaleDescriptions(self._scope_sale_lines())
        for line, percent, cost in self._project_purchase_lines():
            order = line.order_id
            share = percent / 100.0
            uom = _line_uom(line)
            values.append({
                'wizard_id': self.id, 'purchase_id': order.id, 'po_line_id': line.id,
                'partner_id': order.partner_id.id, 'product_id': line.product_id.id,
                'description': descriptions.for_purchase(line),
                'allocation_percent': percent, 'project_qty': line.product_qty * share,
                'uom_id': uom.id if uom else False, 'currency_id': self.currency_id.id,
                'amount_untaxed': cost,
            })
        # A fresh, private set of temporary lines keeps repeated clicks and
        # other open dashboards independent. No purchase document is written.
        model = self.env['dvz.delivery.cost.purchase.line']
        rows = model.create(values) if values else model.browse([])
        action = self._open_records(rows, _('Purchase Orders') + ' - ' + self.account_id.display_name)
        action.update({
            'view_mode': 'list',
            'views': [(self.env.ref('dvz_project_delivery_cost.project_purchase_line_list').id, 'list')],
            'search_view_id': (self.env.ref('dvz_project_delivery_cost.project_purchase_line_search').id,
                               _('Purchase Orders')),
            'context': dict(_READ_ONLY_CONTEXT, search_default_group_purchase=1),
        })
        return action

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

    def _stock_snapshots(self, products):
        """Company-owned internal on-hand, under the current user's ACL/rules."""
        self.ensure_one()
        snapshots = {}
        for product in products:
            if product.type == 'service':
                snapshots[product.id] = (0.0, False, _('Stock quantity is not applicable to service products.'))
            elif not product.is_storable:
                snapshots[product.id] = (0.0, False, _('Stock quantity is unavailable because inventory is not tracked for this product.'))
            else:
                snapshots[product.id] = (0.0, True, '')
        tracked_ids = [identifier for identifier, snapshot in snapshots.items() if snapshot[1]]
        if not tracked_ids:
            return snapshots, ''
        # Replace inherited stock/date/warehouse/owner context. This is a
        # company-wide report subject to record rules, not sudo stock access.
        context = {'allowed_company_ids': [self.company_id.id], 'active_test': False}
        for key in ('lang', 'tz'):
            if self.env.context.get(key):
                context[key] = self.env.context[key]
        quant = self.env['stock.quant'].with_context(context)
        domain = [
            ('product_id', 'in', tracked_ids), ('company_id', '=', self.company_id.id),
            ('location_id.usage', '=', 'internal'), ('owner_id', '=', False),
        ]
        try:
            quant.check_access('read')
            quantities = quant._read_group(domain, ['product_id'], ['quantity:sum'])
        except AccessError:
            warning = _('Stock quantity is unavailable because your access permissions do not allow reading warehouse stock. Accounting costs are still shown.')
            for identifier in tracked_ids:
                snapshots[identifier] = (0.0, False, warning)
            return snapshots, warning
        for product, quantity in quantities:
            if product.id in snapshots:
                # quantity includes reserved units; preserve negative on-hand.
                snapshots[product.id] = (quantity or 0.0, True, '')
        return snapshots, ''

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
        sales = self._scope_sale_lines()
        descriptions = SaleDescriptions(sales)
        source_details = {line.id: line for line in self.line_ids}
        for line in sales:
            quantity = _normalized_quantity(line.qty_delivered, _line_uom(line), line.product_id.uom_id)
            sale_snapshots.append({
                'id': line.id, 'product_id': line.product_id.id, 'so_delivered_qty': quantity,
                'quantity_warning': _('An SO delivery UoM could not be converted to the product UoM.') if quantity is None else '',
            })
        purchase_snapshots = []
        for line in self.line_ids.mapped('po_line_id'):
            share = _po_project_percent(line, self.account_id) / 100.0
            ordered = _normalized_quantity(line.product_qty * share, _line_uom(line), line.product_id.uom_id)
            received = _normalized_quantity(line.qty_received * share, _line_uom(line), line.product_id.uom_id)
            full_ordered = _normalized_quantity(line.product_qty, _line_uom(line), line.product_id.uom_id)
            full_received = _normalized_quantity(line.qty_received, _line_uom(line), line.product_id.uom_id)
            purchase_snapshots.append({
                'id': line.id, 'product_id': line.product_id.id,
                'po_ordered_qty': ordered, 'po_received_qty': received,
                'po_full_ordered_qty': full_ordered, 'po_full_received_qty': full_received,
                'quantity_warning': _('A PO UoM could not be converted to the product UoM.')
                if any(value is None for value in (ordered, received, full_ordered, full_received)) else '',
            })
        grouped = aggregate_cost_rows(snapshots, sale_snapshots, purchase_snapshots)
        commands = []
        scalar_fields = (
            'row_number', 'product_id', 'product_name', 'expense_account_id', 'uom_id',
            'category', 'date', 'description', 'amount', 'direct_cost', 'indirect_cost',
            'quantity', 'unit_cost', 'accounting_quantity_valid', 'unit_cost_available', 'so_delivered_qty',
            'so_quantity_valid', 'po_ordered_qty', 'po_ordered_quantity_valid',
            'po_received_qty', 'po_received_quantity_valid', 'quantity_warning',
            'po_full_ordered_qty', 'po_full_ordered_quantity_valid',
            'po_full_received_qty', 'po_full_received_quantity_valid',
        )
        for group in grouped:
            values = {key: group[key] for key in scalar_fields}
            sources = [source_details[i] for i in group['source_line_ids']]
            values['dvz_cost_description_text'] = (
                descriptions.for_product(group['product_id'])
                or '\n'.join(dict.fromkeys(row.dvz_product_description for row in sources
                                           if row.dvz_product_description))
                or group['product_name']
            )
            if not group['product_id']:
                # Different products can share one no-product expense group.
                names = list(dict.fromkeys(row.product_name for row in sources if row.product_name))
                values['product_name'] = ' / '.join(names)
            # Project stock balance: allocated purchased quantity minus actual SO delivered quantity.
            # Quantities were normalized to the product UoM by aggregate_cost_rows.
            stock_valid = bool(group['product_id'] and group['po_ordered_quantity_valid']
                               and group['so_quantity_valid'])
            stock_qty = (group['po_ordered_qty'] - group['so_delivered_qty']) if stock_valid else 0.0
            values.update(stock_qty=stock_qty, stock_quantity_valid=stock_valid)
            if group['product_id'] and not stock_valid:
                values['quantity_warning'] = '\n'.join(filter(None, [
                    values['quantity_warning'],
                    _('Released/Used Stock cannot be calculated because purchased or delivered quantity is unavailable.'),
                ]))
            for key in ('source_line_ids', 'purchase_ids', 'move_ids', 'partner_ids'):
                values[key] = [fields.Command.set(group[key])]
            commands.append(fields.Command.create(values))
        update = {
            'product_line_ids': [fields.Command.clear()] + commands,
            'product_count': len({group['product_id'] for group in grouped if group['product_id']}),
            'product_group_count': len(grouped),
        }
        self.write(update)

    def _report_latest_stock_rate(self, product):
        """Most recent actual supplier receipt or posted vendor bill, same variant/company."""
        receipt = self.env['stock.move'].search([
            ('company_id', '=', self.company_id.id), ('product_id', '=', product.id),
            ('state', '=', 'done'), ('picking_id', '!=', False),
            ('location_id.usage', '=', 'supplier'),
            ('location_dest_id.usage', '=', 'internal'), ('purchase_line_id', '!=', False),
        ], order='date desc, id desc', limit=1)
        bill_line = self.env['account.move.line'].search([
            ('company_id', '=', self.company_id.id), ('product_id', '=', product.id),
            ('move_id.state', '=', 'posted'), ('move_id.move_type', '=', 'in_invoice'),
            ('quantity', '>', 0), ('display_type', '=', 'product'),
        ], order='date desc, id desc', limit=1)
        # A receipt uses its actual linked purchase price (not current standard
        # cost); a bill uses its own untaxed invoiced price. Both use fixed FX.
        if bill_line and (not receipt or bill_line.date >= fields.Date.to_date(receipt.date)):
            qty = _normalized_quantity(bill_line.quantity, _line_uom(bill_line), product.uom_id)
            return _report_rate(bill_line.price_subtotal, qty, bill_line.currency_id.name)
        if receipt:
            po = receipt.purchase_line_id
            qty = _normalized_quantity(po.product_qty, _line_uom(po), product.uom_id)
            return _report_rate(po.price_subtotal, qty, po.order_id.currency_id.name)
        return None

    def _refresh_product_report_values(self):
        """Refresh ONLY the workbook-facing Product Summary reference values.

        The existing posted-cost groups and Cost Details remain untouched.
        """
        self.ensure_one()
        product_ids = self.product_line_ids.mapped('product_id').ids
        sale_lines = self._scope_sale_lines()
        orders = self.sale_order_id or self.order_ids
        closed = bool(orders) and all(order.locked for order in orders)
        po_lines = self.env['purchase.order.line'].search([
            ('company_id', '=', self.company_id.id), ('product_id', 'in', product_ids),
            ('order_id.state', 'in', ['purchase', 'done']), ('display_type', '=', False),
            ('analytic_distribution', 'in', [self.account_id.id]),
        ])
        moves = self.env['stock.move'].search([
            ('company_id', '=', self.company_id.id), ('state', '=', 'done'),
            ('picking_id', '!=', False), ('product_id', 'in', product_ids),
            '|', ('sale_line_id', 'in', sale_lines.ids),
                 ('origin_returned_move_id.sale_line_id', 'in', sale_lines.ids),
        ]) if sale_lines else self.env['stock.move']
        def sum_known(values):
            return None if any(value is None for value in values) else fsum(values)
        for line in self.product_line_ids:
            product = line.product_id
            if not product:
                line.write({'report_warning': line.quantity_warning or ''})
                continue
            sales = sale_lines.filtered(lambda item: item.product_id == product)
            purchases = po_lines.filtered(lambda item: item.product_id == product
                                           and _po_project_percent(item, self.account_id) > 0)
            ordered = sum_known([_normalized_quantity(item.product_uom_qty, _line_uom(item), product.uom_id)
                                 for item in sales])
            delivered_parts = []
            for move in moves.filtered(lambda item: item.product_id == product):
                sign = (1 if move.location_dest_id.usage == 'customer' and move.location_id.usage != 'customer'
                        else -1 if move.location_id.usage == 'customer' and move.location_dest_id.usage != 'customer'
                        else 0)
                if sign:
                    qty = _normalized_quantity(move.quantity, _line_uom(move), product.uom_id)
                    delivered_parts.append(None if qty is None else sign * qty)
            delivered = sum_known(delivered_parts)
            purchased_parts, received_parts, amounts = [], [], []
            for po in purchases:
                share = _po_project_percent(po, self.account_id) / 100.0
                qty = _normalized_quantity(po.product_qty, _line_uom(po), product.uom_id)
                received = _normalized_quantity(po.qty_received, _line_uom(po), product.uom_id)
                purchased_parts.append(None if qty is None else qty * share)
                received_parts.append(None if received is None else received * share)
                rate = _report_rate(po.price_subtotal, qty, po.order_id.currency_id.name)
                amounts.append(None if rate is None else qty * share * rate)
            purchased, received = sum_known(purchased_parts), sum_known(received_parts)
            po_amount = sum_known(amounts)
            po_rate = po_amount / purchased if po_amount is not None and purchased and purchased > 0 else None
            stock = _report_stock_balance(purchased, delivered, closed)
            stock_rate = self._report_latest_stock_rate(product) if (stock or not purchased) and product.type != 'service' else None
            unit_rate = po_rate if purchases else stock_rate
            warnings = []
            if self.currency_id.name != 'SAR':
                unit_rate = stock_rate = None
                warnings.append(_('SR costing references require a Saudi riyal company currency.'))
            if any(value is None for value in (ordered, delivered, purchased, received)):
                warnings.append(_('A sale, delivery or purchase quantity has an incompatible UoM.'))
            if unit_rate is None:
                warnings.append(_('Unit cost unavailable: no matching priced PO/stock source or unsupported currency.'))
            if stock and stock_rate is None:
                warnings.append(_('Stock cost unavailable: no priced latest inward receipt/vendor bill.'))
            def reference_amount(quantity, rate):
                if self.currency_id.name != 'SAR':
                    return None
                if quantity is not None and quantity == 0:
                    return 0.0
                return quantity * rate if quantity is not None and rate is not None else None
            delivered_amount = reference_amount(delivered, unit_rate)
            stock_amount = reference_amount(stock, stock_rate)
            values = {
                'report_purchase_ids': [fields.Command.set(purchases.mapped('order_id').ids)],
                'report_warning': '\n'.join(warnings),
                'report_stock_rate': stock_rate or 0.0,
            }
            for name, value in (
                ('so_ordered_qty', ordered), ('so_delivered_qty', delivered),
                ('so_to_deliver_qty', ordered - delivered if ordered is not None and delivered is not None else None),
                ('po_ordered_qty', purchased), ('po_received_qty', received),
                ('po_to_receive_qty', purchased - received if purchased is not None and received is not None else None),
                ('qty_to_order', ordered - purchased if ordered is not None and purchased is not None else None),
                ('stock_qty', stock), ('unit_cost', unit_rate),
                ('po_ordered_amount', reference_amount(purchased, unit_rate)),
                ('so_delivered_amount', delivered_amount), ('stock_amount', stock_amount),
            ):
                values['report_' + name] = value if value is not None else 0.0
                values['report_' + name + '_valid'] = value is not None
            line.write(values)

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
        skipped = 0
        # Classification is project-wide and therefore stable when only the
        # SO delivery filter changes. Service lines are deliberately retained.
        project_sales = orders.mapped('order_line').filtered(
            lambda line: line.product_id and not line.display_type and not line.is_downpayment
        )
        project_product_ids = set(project_sales.mapped('product_id').ids)
        descriptions = SaleDescriptions(self.sale_order_id.order_line if self.sale_order_id else project_sales)
        for line in analytic_lines:
            journal_item = line.move_line_id if 'move_line_id' in line._fields else False
            if (not journal_item or journal_item.move_id.state != 'posted'
                    or journal_item.account_id.account_type not in ('expense', 'expense_direct_cost', 'expense_depreciation')):
                skipped += 1
                continue
            other_reason = _other_expense_reason(journal_item.product_id, project_product_ids)
            move = journal_item.move_id
            po_line = journal_item.purchase_line_id if 'purchase_line_id' in journal_item._fields else False
            display_product, sale_text = descriptions.resolve(line, journal_item, po_line)
            po_line = po_line if po_line and po_line.product_id == journal_item.product_id else False
            purchase = po_line.order_id if po_line else False
            direct = bool(purchase) or journal_item.account_id.account_type == 'expense_direct_cost'
            # Accounting remains authoritative for allocation, currency and sign.
            amount = -line.amount
            quantity = line.unit_amount
            snapshots.append({
                'source_id': line.id, 'date': line.date, 'description': line.name,
                'category': 'direct' if direct else 'indirect',
                'is_other_expense': bool(other_reason), 'other_expense_reason': other_reason,
                'partner_id': move.partner_id.id, 'purchase_id': purchase.id if purchase else False,
                'move_id': move.id, 'journal_item_id': journal_item.id,
                'expense_account_id': journal_item.account_id.id,
                'analytic_line_id': line.id, 'amount': amount, 'quantity': quantity,
                'unit_cost': amount / quantity if quantity else 0.0,
                'product_id': journal_item.product_id.id,
                'dvz_display_product_id': display_product.id if display_product and not journal_item.product_id else False,
                'dvz_cost_description_text': sale_text or _('No linked sales order description'),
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
            'All eligible project expenses are retained, including service costs and costs '
            'without an SO product. Other Expenses is a subset already included in Total Cost: '
            'services, no-product costs, and products outside all confirmed project SOs. '
            'SO selling prices are not added as accounting costs. '
            'Product Summary uses confirmed PO quantities and receipts allocated to the project, '
            'SO order quantities and completed net customer deliveries. Positive purchased-minus-delivered '
            'stock is shown only after all scoped SOs are locked; negative used stock is shown immediately. '
            'No inventory transfer is created. Product Summary rates are from matching POs (weighted by '
            'project quantity) and stock rates from the latest priced supplier receipt/vendor bill; fixed '
            'SR conversion: USD 3.75, EUR 4.05, AED 1.02, GBP 4.75. Reference amounts are not posted costs. '
            'Cost Details retains allocated accounting unit cost and original contextual quantities. '
            'SO/PO quantities '
            'are counted once per original order line in Product Summary. Project PO/received '
            'quantities use the selected project\'s exact share of the original PO line\'s current '
            'analytic distribution; unallocated quantities are excluded. Full PO quantities '
            'remain available as hidden audit columns. Accounting money and actual SO delivered '
            'quantities are not multiplied by the PO share again. Cost Details repeats '
            'those context quantities, so do not total them there. Project value and customer '
            'invoices cover all confirmed project Sales Orders; project value is not recognized revenue.'
        ) % skipped
        if self.sale_order_id:
            note += _(' SO order and delivery quantities are filtered to %s; accounting costs and expense classification remain project-wide.') % self.sale_order_id.name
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
        self._refresh_product_report_values()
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
        # This export explicitly labels monetary values SAR; never mislabel a
        # different company/project currency without conversion.
        if self.currency_id.name != 'SAR':
            from odoo.exceptions import UserError
            raise UserError('The SR export requires a Saudi riyal company currency; current currency is %s.' % self.currency_id.name)
        currency_label = _currency_label(self.currency_id.name)
        wrapped_text = book.add_format({'text_wrap': True, 'valign': 'vcenter'})
        head = book.add_format({'bold': True, 'bg_color': '#17365D', 'font_color': 'white', 'text_wrap': True, 'align': 'left', 'valign': 'vcenter'})
        money = book.add_format({'num_format': '"%s "#,##0.00;[Red]"%s "(#,##0.00)' % (currency_label, currency_label), 'align': 'center'})
        qty_format = book.add_format({'num_format': '#,##0.####;[Red](#,##0.####)', 'align': 'center'})
        count_format = book.add_format({'num_format': '0', 'align': 'center'})
        percent_format = book.add_format({'num_format': '0.00"%"', 'align': 'center'})
        total_format = book.add_format({'bold': True, 'top': 1, 'num_format': '"%s "#,##0.00;[Red]"%s "(#,##0.00)' % (currency_label, currency_label), 'align': 'center'})
        total_qty_format = book.add_format({'bold': True, 'top': 1, 'num_format': '#,##0.####;[Red](#,##0.####)', 'align': 'center'})
        total_count_format = book.add_format({'bold': True, 'top': 1, 'num_format': '0', 'align': 'center'})
        # Reference workbook layout (Project_Costing 12.07.26): keep all 39
        # columns in the original order. Monetary comparisons are formulas,
        # while posted accounting costs remain independently sourced.
        products = book.add_worksheet('Product Summary')
        products.activate()
        products.freeze_panes(2, 0)
        products.set_column(0, 0, 7)
        products.set_column(1, 2, 18)
        products.set_column(3, 3, 21)
        products.set_column(4, 5, 43)
        products.set_column(6, 6, 3)
        products.set_column(7, 14, 19)
        products.set_column(15, 15, 3)
        products.set_column(16, 16, 21)
        products.set_column(17, 17, 3)
        products.set_column(18, 21, 22)
        products.set_column(22, 38, 22)
        for column in (1, 2, 4, 23, 24, 25, 26, 27, 32, 33, 34, 35, 36, 37, 38):
            products.set_column(column, column, 18 if column in (1, 2) else 43 if column == 4 else 22, None, {'hidden': True})
        products.set_row(0, 24)
        products.set_row(1, 62)
        group_head = book.add_format({'bold': True, 'bg_color': '#DCEAF6', 'align': 'center', 'valign': 'vcenter', 'border': 1})
        products.merge_range('H1:J1', 'SALE MODULE', group_head)
        products.merge_range('L1:O1', 'PURCHASE MODULE', group_head)
        product_headers = [
            'No.', 'Date', 'Category', 'Product Code', 'Description', 'Description', '',
            'Sale Order Qty ', 'SO Delivered Qty', 'SO Qty to be delivered', '',
            'Purchase Order Qty', 'PO Received Qty ', 'PO Qty to be Received', 'Qty to be Ordered', '',
            'Qty Released/\nUsed from Stock', '', 'Unit Cost\nIn SR',
            'Total Cost\nIn SR\n(Purchased)', 'Material Cost\nIn SR\n(Delivered)',
            'Released/Used Stock Cost\nIn SR', 'Remarks', 'UoM', 'Accounting Qty',
            'Allocated Cost', 'Direct cost', 'Indirect cost', 'Suppliers', 'POs',
            'Bills / Journals', 'Overall Cost\nIn SR', 'Source entries',
            'Analytic source IDs', 'Quantity notes', 'PO line IDs', 'Journal item IDs',
            'Full PO Qty', 'Full Received Qty',
        ]
        products.write_row(1, 0, product_headers, head)
        categories = dict(self.env['dvz.delivery.cost.product.line']._fields['category'].selection)
        for index, line in enumerate(self.product_line_ids, 2):
            values = [
                line.row_number, str(line.date or ''), categories.get(line.category, ''),
                line.dvz_product_code or '', line.product_name or '',
                line.dvz_product_description or line.product_name or '', '', line.report_so_ordered_qty, line.report_so_delivered_qty, None, '',
                line.report_po_ordered_qty, line.report_po_received_qty, None, None, '',
                line.report_stock_qty, '', line.report_unit_cost, None, None, None,
                line.report_warning or '', line.uom_id.name or '', line.quantity,
                line.amount, line.direct_cost, line.indirect_cost,
                ', '.join(line.partner_ids.mapped('display_name')),
                ', '.join(line.report_purchase_ids.mapped('name')),
                ', '.join(line.move_ids.mapped('name')), line.amount,
                line.source_count,
                ', '.join(map(str, line.source_line_ids.mapped('analytic_line_id').ids)),
                line.quantity_warning or '',
                ', '.join(map(str, line.source_line_ids.mapped('po_line_id').ids)),
                ', '.join(map(str, line.source_line_ids.mapped('journal_item_id').ids)),
                line.po_full_ordered_qty, line.po_full_received_qty,
            ]
            products.write_row(index, 0, values)
            products.write(index, 5, values[5], wrapped_text)
            r = index + 1
            for column, name in ((7, 'so_ordered_qty'), (8, 'so_delivered_qty'),
                                 (11, 'po_ordered_qty'), (12, 'po_received_qty'), (16, 'stock_qty')):
                if getattr(line, 'report_' + name + '_valid'):
                    products.write_number(index, column, values[column], qty_format)
                else:
                    products.write_blank(index, column, None, qty_format)
            for column, name, formula in (
                (9, 'so_to_deliver_qty', '=H%d-I%d' % (r, r)),
                (13, 'po_to_receive_qty', '=L%d-M%d' % (r, r)),
                (14, 'qty_to_order', '=H%d-L%d' % (r, r)),
            ):
                if getattr(line, 'report_' + name + '_valid'):
                    products.write_formula(index, column, formula, qty_format, getattr(line, 'report_' + name))
                else:
                    products.write_blank(index, column, None, qty_format)
            if line.report_unit_cost_valid:
                products.write_number(index, 18, line.report_unit_cost, money)
            else:
                products.write_blank(index, 18, None, money)
            for column, name, formula in (
                (19, 'po_ordered_amount', '=L%d*S%d' % (r, r)),
                (20, 'so_delivered_amount', '=I%d*S%d' % (r, r)),
                (21, 'stock_amount', '=Q%d*%.15g' % (r, line.report_stock_rate)),
            ):
                if getattr(line, 'report_' + name + '_valid'):
                    products.write_formula(index, column, formula, money, getattr(line, 'report_' + name))
                else:
                    products.write_blank(index, column, None, money)
            for column, valid in ((24, line.accounting_quantity_valid), (37, line.po_full_ordered_quantity_valid),
                                  (38, line.po_full_received_quantity_valid)):
                if valid:
                    products.write_number(index, column, values[column], qty_format)
                else:
                    products.write_blank(index, column, None, qty_format)
            for column in (25, 26, 27, 31):
                products.write_number(index, column, values[column], money)
            products.write_number(index, 32, values[32], count_format)
        products.autofilter(1, 0, len(self.product_line_ids) + 1, len(product_headers) - 1)
        total_row = len(self.product_line_ids) + 2
        products.write(total_row, 5, 'Total', total_format)
        for column, value in ((25, self.total_cost), (26, self.direct_cost),
                              (27, self.indirect_cost), (31, self.total_cost)):
            products.write_number(total_row, column, value, total_format)
        # Excel SUM formulas total the exact visible source columns.
        report_totals = {7: 'so_ordered_qty', 8: 'so_delivered_qty', 9: 'so_to_deliver_qty',
                         11: 'po_ordered_qty', 12: 'po_received_qty', 13: 'po_to_receive_qty',
                         14: 'qty_to_order', 16: 'stock_qty', 19: 'po_ordered_amount',
                         20: 'so_delivered_amount', 21: 'stock_amount'}
        def report_total(column):
            name = report_totals[column]
            return fsum(getattr(line, 'report_' + name) for line in self.product_line_ids
                        if getattr(line, 'report_' + name + '_valid'))
        for column, letter in ((7, 'H'), (8, 'I'), (9, 'J'), (11, 'L'), (12, 'M'),
                               (13, 'N'), (14, 'O'), (16, 'Q'), (24, 'Y'),
                               (37, 'AL'), (38, 'AM')):
            products.write_formula(total_row, column, '=SUM(%s3:%s%d)' % (
                letter, letter, total_row), total_qty_format, report_total(column) if column in report_totals else 0)
        for column, letter in ((19, 'T'), (20, 'U'), (21, 'V')):
            products.write_formula(total_row, column, '=SUM(%s3:%s%d)' % (
                letter, letter, total_row), total_format, report_total(column))
        products.write_formula(total_row, 32, '=SUM(AG3:AG%d)' % total_row, total_count_format)
        products.write(total_row + 2, 5, 'PO and delivered reference costs = quantity × PO unit cost (stock rate if no PO). Stock cost uses the latest inward/vendor bill rate. Fixed SR: USD 3.75, EUR 4.05, AED 1.02, GBP 4.75. Overall Cost remains posted accounting cost.')
        products.write(total_row + 3, 5, 'Qty Released/Used from Stock = Purchase Order Qty − SO Delivered Qty. Negative used stock is shown immediately; positive excess appears only when scoped SOs are locked. Report only; no inventory transfer.')
        detail = book.add_worksheet('Cost Details')
        detail.freeze_panes(1, 0)
        detail.set_column(0, 0, 7)
        detail.set_column(1, 34, 20)
        detail.set_column(6, 6, 34)
        detail.set_column(7, 7, 45)
        for column in (1, 3, 5):
            detail.set_column(column, column, 26 if column not in (3, 7) else 45, None, {'hidden': True})
        detail.set_column(26, 27, 20, None, {'hidden': True})
        for column in (9, 12, 14, 24, 30):
            detail.set_column(column, column, 20, None, {'hidden': True})
        detail.set_column(28, 28, 28, None, {'hidden': True})
        detail.set_column(30, 30, 20, None, {'hidden': True})
        detail.set_column(31, 34, 24, None, {'hidden': True})
        detail_headers = [
            'No.', 'Date', 'Category', 'Description', 'Supplier', 'Product Code', 'Product',
            'Description', 'Delivered Qty', 'SO Qty UoM', 'Purchased Qty',
            'Project Received Qty', 'PO Qty UoM', 'Analytic Qty', 'Analytic UoM',
            'Unit Cost', 'PO', 'PO line ID', 'Cost Source', 'Bill / Journal',
            'Journal item ID', 'Analytic source ID', 'Expense Account', 'Payment status', 'Allocated Cost',
            'Project Allocation %', 'Full PO Qty', 'Full Received Qty',
            'Expense Group',
            'Released/Used Stock', 'Stock UoM', 'Delivered Amount', 'Purchased Amount',
            'Stock Amount', 'Receipt Amount',
        ]
        detail.write_row(0, 0, detail_headers, head)
        detail.set_row(0, 43)
        detail_categories = dict(self.env['dvz.delivery.cost.summary.line']._fields['category'].selection)
        sources = dict(self.env['dvz.delivery.cost.summary.line']._fields['cost_source'].selection)
        expense_groups = dict(self.env['dvz.delivery.cost.summary.line']._fields['other_expense_reason'].selection)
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
                line.po_project_percent, line.po_full_ordered_qty, line.po_full_received_qty,
                expense_groups.get(line.other_expense_reason, ''),
                line.stock_qty, line.stock_uom_id.name or '',
                line.so_delivered_amount, line.po_ordered_amount, line.stock_amount,
                line.po_received_amount,
            ]
            detail.write_row(index, 0, values)
            detail.write(index, 7, values[7], wrapped_text)
            for column in (8, 10, 11, 13, 26, 27, 29):
                detail.write_number(index, column, values[column], qty_format)
            detail.write_number(index, 25, line.po_project_percent, percent_format)
            for column in (15, 24, 31, 32, 33, 34):
                detail.write_number(index, column, values[column], money)
            if not line.stock_quantity_valid:
                detail.write_blank(index, 29, None, qty_format)
            for column, valid in ((31, line.so_delivered_amount_valid), (32, line.po_ordered_amount_valid),
                                  (33, line.stock_amount_valid),
                                  (34, line.po_received_amount_valid)):
                if not valid:
                    detail.write_blank(index, column, None, money)
        detail.autofilter(0, 0, len(self.line_ids), len(detail_headers) - 1)
        detail.write(len(self.line_ids) + 1, 6, 'Total', total_format)
        detail.write_number(len(self.line_ids) + 1, 24, self.total_cost, total_format)
        expenses = book.add_worksheet('Other Expenses')
        expenses.freeze_panes(1, 0)
        expenses.set_column(0, 0, 7)
        expenses.set_column(1, 16, 22)
        expenses.set_column(2, 2, 30)
        expenses.set_column(6, 7, 35)
        for column in (1, 3, 5, 15, 16):
            expenses.set_column(column, column, 42 if column == 3 else 22, None, {'hidden': True})
        expense_headers = [
            'Cost Detail No.', 'Date', 'Expense Group', 'Description', 'Supplier',
            'Product Code', 'Product', 'Expense Account', 'PO', 'PO line ID',
            'Bill / Journal', 'Journal item ID', 'Analytic source ID', 'Payment status',
            'Allocated Cost', 'Analytic Qty', 'Analytic UoM',
        ]
        expenses.write_row(0, 0, expense_headers, head)
        expenses.set_row(0, 43)
        other_lines = self._other_expense_lines()
        for index, line in enumerate(other_lines, 1):
            expenses.write_row(index, 0, [
                line.row_number, str(line.date or ''), expense_groups.get(line.other_expense_reason, ''),
                line.description or '', line.partner_id.display_name or '', line.dvz_product_code or '',
                line.product_name or '', line.expense_account_id.display_name or '',
                line.purchase_id.name or '', line.po_line_id.id or '', line.move_id.name or '',
                line.journal_item_id.id or '', line.analytic_line_id.id or '', line.payment_status or '',
                line.amount, line.quantity, line.uom_id.name or '',
            ])
            expenses.write_number(index, 14, line.amount, money)
            expenses.write_number(index, 15, line.quantity, qty_format)
        expenses.autofilter(0, 0, len(other_lines), len(expense_headers) - 1)
        expenses.write(len(other_lines) + 1, 6, 'Other Expenses (included in Total Cost)', total_format)
        expenses.write_number(len(other_lines) + 1, 14, self.other_expense_total, total_format)
        expenses.write(len(other_lines) + 3, 6, 'This sheet is a subset of Cost Details. Its signed total is already included in project Total Cost and must not be added again.')
        summary = book.add_worksheet('Summary')
        summary.set_column(0, 0, 35)
        summary.set_column(1, 1, 95)
        summary.write_row(0, 0, ['Project Costing', self.name], head)
        metrics = [
            ('Currency', currency_label), ('Project contract value', self.project_value),
            ('Direct cost', self.direct_cost), ('Indirect cost', self.indirect_cost),
            ('Total cost', self.total_cost), ('Contract value less displayed cost', self.profit),
            ('Margin %', self.margin), ('Project posted invoices excl VAT', self.invoiced),
            ('Project outstanding incl VAT', self.outstanding), ('Products', self.product_count),
            ('Summary rows (including no-product expenses)', self.product_group_count),
            ('Included cost source entries', self.transaction_count),
            ('Sales Orders', self.sale_order_count), ('Purchase Orders', self.purchase_order_count),
            ('Vendor bills / credit notes', self.vendor_bill_count),
            ('Customer invoices / credit notes', self.customer_invoice_count),
            ('Other expense source entries', self.other_expense_count),
            ('Other Expenses (included in Total Cost)', self.other_expense_total),
            ('SO delivery scope', self.sale_order_id.name or 'All confirmed project SOs'), ('Scope', self.note),
        ]
        for index, (label, value) in enumerate(metrics, 1):
            summary.write(index, 0, label)
            number_format = count_format if isinstance(value, int) else money if isinstance(value, float) else None
            summary.write(index, 1, value, number_format)
        invoices = book.add_worksheet('Customer Invoices')
        invoices.set_column(0, 4, 24)
        invoices.write_row(0, 0, ['Invoice', 'Date', 'Currency', 'Untaxed (signed)', 'Residual (signed)'], head)
        for index, move in enumerate(self.invoice_ids, 1):
            sign = -1 if move.move_type == 'out_refund' else 1
            invoices.write_row(index, 0, [move.name, str(move.invoice_date or ''), _currency_label(move.currency_id.name)])
            invoices.write_number(index, 3, sign * move.amount_untaxed, money)
            invoices.write_number(index, 4, sign * move.amount_residual, money)
        book.close()
        self.write({'export_file': base64.b64encode(stream.getvalue()), 'export_name': 'Project_Costing.xlsx'})
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content?model=%s&id=%s&field=export_file&filename_field=export_name&download=true' % (self._name, self.id),
            'target': 'self',
        }


class CostPurchaseLine(models.TransientModel):
    _name = 'dvz.delivery.cost.purchase.line'
    _description = 'Project Purchase Order Line'
    _order = 'purchase_id, id'
    _rec_name = 'description'

    wizard_id = fields.Many2one('dvz.delivery.cost.summary', required=True, ondelete='cascade', index=True)
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', required=True, readonly=True, ondelete='cascade')
    po_line_id = fields.Many2one('purchase.order.line', string='PO Line', required=True, readonly=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', string='Vendor', readonly=True)
    product_id = fields.Many2one('product.product', string='Product', readonly=True)
    description = fields.Text(string='Description', readonly=True)
    allocation_percent = fields.Float(string='Share (%)', digits=(16, 4), aggregator=False, readonly=True)
    project_qty = fields.Float(string='Project Qty', digits='Product Unit of Measure', aggregator=False, readonly=True)
    uom_id = fields.Many2one('uom.uom', string='Unit', readonly=True)
    currency_id = fields.Many2one('res.currency', required=True, readonly=True)
    amount_untaxed = fields.Monetary(string='Project Cost', readonly=True, aggregator='sum',
                                     help='Allocated PO line subtotal in company currency, excluding VAT.')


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
    is_other_expense = fields.Boolean(string='Other Expense', readonly=True)
    other_expense_reason = fields.Selection([
        ('service', 'Service product'),
        ('no_product', 'No product / project expense'),
        ('other_product', 'Product outside project SOs'),
    ], string='Expense Group', readonly=True)
    partner_id = fields.Many2one('res.partner')
    purchase_id = fields.Many2one('purchase.order')
    po_line_id = fields.Many2one('purchase.order.line', readonly=True, string='Matched PO Line',
                               help='Exact PO line linked to the posted journal item, with the same product.')
    po_ordered_qty = fields.Float(string='Purchased Qty', compute='_compute_po_quantity', readonly=True,
                                  digits='Product Unit of Measure', help='Full matched PO line quantity × selected project allocation %, in PO Qty UoM. Unallocated share is excluded. Repeats across cost rows; do not sum here.')
    po_received_qty = fields.Float(string='Project Received Qty', compute='_compute_po_quantity', readonly=True,
                                   digits='Product Unit of Measure', help='Full received quantity × selected project allocation %, in PO Qty UoM.')
    po_project_percent = fields.Float(string='Project Allocation %', compute='_compute_po_quantity', readonly=True,
                                      digits=(16, 4), help='Exact selected account share in the original PO line analytic distribution. Partial shares are not normalized to 100%.')
    po_full_ordered_qty = fields.Float(string='Full PO Qty', compute='_compute_po_quantity', readonly=True,
                                       digits='Product Unit of Measure', help='Full original matched PO line quantity before project allocation, in PO Qty UoM.')
    po_full_received_qty = fields.Float(string='Full Received Qty', compute='_compute_po_quantity', readonly=True,
                                        digits='Product Unit of Measure', help='Full received quantity before project allocation, in PO Qty UoM.')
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
    stock_qty = fields.Float(string='Released/Used Stock', compute='_compute_stock_quantity', readonly=True,
                              digits='Product Unit of Measure',
                              help='Purchased Qty minus Delivered Qty for this project, in product UoM; repeats across source rows.')
    stock_quantity_valid = fields.Boolean(compute='_compute_stock_quantity', readonly=True)
    stock_uom_id = fields.Many2one('uom.uom', string='Stock UoM', compute='_compute_stock_quantity', readonly=True)
    so_delivered_amount = fields.Monetary(string='Delivered Amount', compute='_compute_reference_amounts', readonly=True)
    so_delivered_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    po_ordered_amount = fields.Monetary(string='Purchased Amount', compute='_compute_reference_amounts', readonly=True)
    po_ordered_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    po_received_amount = fields.Monetary(string='Receipt Amount', compute='_compute_reference_amounts', readonly=True,
        help='Reference only: project-allocated received quantity multiplied by allocated accounting unit cost; not supplier invoice value.')
    po_received_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    stock_amount = fields.Monetary(string='Stock Amount', compute='_compute_reference_amounts', readonly=True,
                                   help='Purchased Qty minus Delivered Qty converted to analytic UoM, multiplied by allocated unit cost.')
    stock_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    so_delivered_qty = fields.Float(
        string='Delivered Qty', compute='_compute_so_delivered_qty', digits='Product Unit of Measure', readonly=True,
        help='Odoo delivered quantity in SO Qty UoM across unique scope SO lines, including the effect '
             'of returns reflected by Odoo. Repeats across accounting rows; do not sum it here.',
    )
    so_uom_id = fields.Many2one('uom.uom', string='SO Qty UoM', compute='_compute_so_delivered_qty')
    so_quantity_warning = fields.Char(compute='_compute_so_delivered_qty')
    unit_cost = fields.Monetary(string='Unit Cost',
                                help='Signed allocated accounting cost divided by original analytic quantity, not SO delivered quantity or supplier unit price.')
    product_id = fields.Many2one('product.product')
    product_name = fields.Char(string='Product', compute='_compute_product_name')
    dvz_display_product_id = fields.Many2one('product.product', readonly=True,
                                              help='Display only. Does not change the accounting product or quantities.')
    dvz_product_code = fields.Char(string='Product Code', compute='_compute_product_name')
    # Older databases may have a JSONB column for the former product-name
    # relation. Keep the public field read-only and never write to that column.
    dvz_cost_description_text = fields.Text(
        string='Costing Description Snapshot', readonly=True, store=True, translate=False,
    )
    dvz_product_description = fields.Text(
        string='Description', related='dvz_cost_description_text', store=False,
        translate=False, readonly=True, compute_sudo=False,
        help='Sales order line description or the available source text.',
    )
    uom_id = fields.Many2one('uom.uom', string='Analytic UoM')
    has_so_delivery_moves = fields.Boolean(string='Has Delivery Lines', compute='_compute_has_so_delivery_moves')

    @api.depends('product_id.name', 'product_id.default_code', 'dvz_display_product_id.name',
                 'dvz_display_product_id.default_code', 'expense_account_id.name')
    def _compute_product_name(self):
        for line in self:
            product = line.product_id or line.dvz_display_product_id
            line.dvz_product_code = product.default_code if product else False
            line.product_name = product.name if product else (
                line.expense_account_id.display_name if line.expense_account_id else _('No product')
            )

    @api.depends('po_line_id', 'po_line_id.product_qty', 'po_line_id.qty_received',
                 'po_line_id.analytic_distribution', 'wizard_id.account_id')
    def _compute_po_quantity(self):
        for line in self:
            po_line = line.po_line_id
            line.po_project_percent = _po_project_percent(po_line, line.wizard_id.account_id)
            line.po_full_ordered_qty = po_line.product_qty if po_line else 0.0
            line.po_full_received_qty = po_line.qty_received if po_line else 0.0
            share = line.po_project_percent / 100.0
            line.po_ordered_qty = line.po_full_ordered_qty * share
            line.po_received_qty = line.po_full_received_qty * share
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

    @api.depends('product_id', 'wizard_id.product_line_ids', 'wizard_id.product_line_ids.stock_qty',
                 'wizard_id.product_line_ids.stock_quantity_valid', 'wizard_id.product_line_ids.uom_id')
    def _compute_stock_quantity(self):
        for line in self:
            summary = next((item for item in line.wizard_id.product_line_ids
                            if line.product_id and item.product_id == line.product_id), False)
            line.stock_uom_id = summary.uom_id if summary else line.product_id.uom_id
            line.stock_quantity_valid = bool(summary and summary.stock_quantity_valid)
            line.stock_qty = summary.stock_qty if line.stock_quantity_valid else 0.0

    @api.depends('so_delivered_qty', 'so_uom_id', 'so_quantity_warning', 'po_ordered_qty', 'po_received_qty', 'po_uom_id',
                 'stock_qty', 'stock_uom_id', 'stock_quantity_valid', 'quantity', 'uom_id', 'unit_cost')
    def _compute_reference_amounts(self):
        for line in self:
            rate_valid = bool(line.quantity)
            delivered = _normalized_quantity(line.so_delivered_qty, line.so_uom_id, line.uom_id)
            ordered = _normalized_quantity(line.po_ordered_qty, line.po_uom_id, line.uom_id)
            received = _normalized_quantity(line.po_received_qty, line.po_uom_id, line.uom_id)
            stock = _normalized_quantity(line.stock_qty, line.stock_uom_id, line.uom_id)
            line.so_delivered_amount, line.so_delivered_amount_valid = quantity_rate_amount(
                delivered, line.unit_cost, quantity_valid=not line.so_quantity_warning, rate_valid=rate_valid,
            )
            line.po_ordered_amount, line.po_ordered_amount_valid = quantity_rate_amount(ordered, line.unit_cost, rate_valid=rate_valid)
            line.po_received_amount, line.po_received_amount_valid = quantity_rate_amount(
                received, line.unit_cost, rate_valid=rate_valid,
            )
            line.stock_amount, line.stock_amount_valid = quantity_rate_amount(
                stock, line.unit_cost, quantity_valid=line.stock_quantity_valid, rate_valid=rate_valid,
            )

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
    # Older databases may have a JSONB column for the former product-name
    # relation. Keep the public field read-only and never write to that column.
    dvz_cost_description_text = fields.Text(
        string='Costing Description Snapshot', readonly=True, store=True, translate=False,
    )
    dvz_product_description = fields.Text(
        string='Description', related='dvz_cost_description_text', store=False,
        translate=False, readonly=True, compute_sudo=False,
        help='Sales order line description or the available source text.',
    )
    expense_account_id = fields.Many2one('account.account', readonly=True, string='Expense Account (no product)')
    uom_id = fields.Many2one('uom.uom', readonly=True)
    stock_qty = fields.Float(string='Released/Used Stock', readonly=True, digits='Product Unit of Measure',
                              help='Purchased Qty minus Delivered Qty for this project, in product UoM; may be negative.')
    stock_quantity_valid = fields.Boolean(readonly=True)
    # Worksheet-compatible reference quantities; these never affect posted cost.
    so_ordered_qty = fields.Float(string='Sale Order Qty', compute='_compute_order_gap_quantities',
        digits='Product Unit of Measure', readonly=True)
    so_ordered_qty_valid = fields.Boolean(compute='_compute_order_gap_quantities', readonly=True)
    so_to_deliver_qty = fields.Float(string='SO Qty to be delivered',
        compute='_compute_order_gap_quantities', digits='Product Unit of Measure', readonly=True)
    po_to_receive_qty = fields.Float(string='PO Qty to be Received',
        compute='_compute_order_gap_quantities', digits='Product Unit of Measure', readonly=True)
    qty_to_order = fields.Float(string='Qty to be Ordered',
        compute='_compute_order_gap_quantities', digits='Product Unit of Measure', readonly=True)

    @api.depends('wizard_id.order_ids', 'wizard_id.sale_order_id', 'product_id',
                 'so_delivered_qty', 'so_quantity_valid', 'po_ordered_qty',
                 'po_ordered_quantity_valid', 'po_received_qty', 'po_received_quantity_valid')
    def _compute_order_gap_quantities(self):
        by_wizard = {}
        for line in self:
            wizard = line.wizard_id
            if wizard.id not in by_wizard:
                ordered_by_product = {}
                orders = wizard.sale_order_id if wizard.sale_order_id else wizard.order_ids
                for sale_line in orders.mapped('order_line'):
                    if not sale_line.product_id or sale_line.display_type or sale_line.is_downpayment:
                        continue
                    quantity = _normalized_quantity(
                        sale_line.product_uom_qty, _line_uom(sale_line), sale_line.product_id.uom_id)
                    if quantity is not None:
                        key = sale_line.product_id.id
                        ordered_by_product[key] = ordered_by_product.get(key, 0.0) + quantity
                by_wizard[wizard.id] = ordered_by_product
            quantities = by_wizard[wizard.id]
            valid = bool(line.product_id and line.product_id.id in quantities)
            ordered = quantities.get(line.product_id.id, 0.0) if line.product_id else 0.0
            line.so_ordered_qty_valid = valid
            line.so_ordered_qty = ordered if valid else 0.0
            line.so_to_deliver_qty = ordered - line.so_delivered_qty if valid and line.so_quantity_valid else 0.0
            line.po_to_receive_qty = (line.po_ordered_qty - line.po_received_qty
                                      if line.po_ordered_quantity_valid and line.po_received_quantity_valid else 0.0)
            line.qty_to_order = ordered - line.po_ordered_qty if valid and line.po_ordered_quantity_valid else 0.0

    receipt_stock_qty = fields.Float(string='Stock Qty', compute='_compute_receipt_stock_qty',
        readonly=True, digits='Product Unit of Measure',
        help='Project allocated Receipt Quantity minus Delivered Quantity, in product UoM. This is a project balance, not warehouse on-hand.')
    receipt_stock_qty_valid = fields.Boolean(compute='_compute_receipt_stock_qty', readonly=True)

    @api.depends('po_received_qty', 'po_received_quantity_valid', 'so_delivered_qty', 'so_quantity_valid')
    def _compute_receipt_stock_qty(self):
        for line in self:
            valid = bool(line.product_id and line.po_received_quantity_valid and line.so_quantity_valid)
            line.receipt_stock_qty_valid = valid
            line.receipt_stock_qty = (line.po_received_qty - line.so_delivered_qty) if valid else 0.0

    so_delivered_amount = fields.Monetary(string='Delivered Amount', compute='_compute_reference_amounts', readonly=True)
    so_delivered_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    po_ordered_amount = fields.Monetary(string='Purchased Amount', compute='_compute_reference_amounts', readonly=True)
    po_ordered_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    po_received_amount = fields.Monetary(string='Receipt Amount', compute='_compute_reference_amounts', readonly=True,
        help='Reference only: project-allocated received quantity multiplied by allocated accounting unit cost; not supplier invoice value.')
    po_received_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    stock_amount = fields.Monetary(string='Stock Amount', compute='_compute_reference_amounts', readonly=True,
                                   help='Purchased Qty minus Delivered Qty, multiplied by allocated accounting unit cost. Reference comparison only.')
    stock_amount_valid = fields.Boolean(compute='_compute_reference_amounts', readonly=True)
    so_delivered_qty = fields.Float(string='Delivered Qty', readonly=True, digits='Product Unit of Measure',
                                    help='Unique scope SO line quantities in product UoM. Accounting row count does not multiply this quantity.')
    so_quantity_valid = fields.Boolean(readonly=True)
    po_ordered_qty = fields.Float(string='Purchased Qty', readonly=True, digits='Product Unit of Measure',
                                  help='Unique linked PO line quantities × each line\'s selected project share, normalized to product UoM. Only PO lines linked to included accounting sources are included; unallocated shares are excluded.')
    po_ordered_quantity_valid = fields.Boolean(readonly=True)
    po_received_qty = fields.Float(string='Project Received Qty', readonly=True, digits='Product Unit of Measure')
    po_received_quantity_valid = fields.Boolean(readonly=True)
    po_full_ordered_qty = fields.Float(string='Full PO Qty', readonly=True, digits='Product Unit of Measure',
                                       help='Unique original linked PO quantities before project allocation, normalized to product UoM.')
    po_full_ordered_quantity_valid = fields.Boolean(readonly=True)
    po_full_received_qty = fields.Float(string='Full Received Qty', readonly=True, digits='Product Unit of Measure')
    po_full_received_quantity_valid = fields.Boolean(readonly=True)
    quantity = fields.Float(string='Accounting Qty', readonly=True, digits='Product Unit of Measure')
    accounting_quantity_valid = fields.Boolean(readonly=True)
    unit_cost_available = fields.Boolean(readonly=True)
    quantity_warning = fields.Text(string='Quantity Notes', readonly=True)
    unit_cost = fields.Monetary(string='Unit Cost', readonly=True,
                                help='Signed allocated cost / normalized signed accounting quantity. Not supplier price or valuation of SO delivered quantity.')
    amount = fields.Monetary(string='Allocated Cost', readonly=True)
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

    # Report-only figures specified in the annotated Product Summary workbook.
    report_purchase_ids = fields.Many2many('purchase.order', 'dvz_cost_product_report_po_rel',
        'product_line_id', 'purchase_id', readonly=True)
    report_warning = fields.Text(string='Remarks', readonly=True)
    report_stock_rate = fields.Float(readonly=True, digits=(16, 8))
    report_so_ordered_qty = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_so_ordered_qty_valid = fields.Boolean(readonly=True)
    report_so_delivered_qty = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_so_delivered_qty_valid = fields.Boolean(readonly=True)
    report_so_to_deliver_qty = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_so_to_deliver_qty_valid = fields.Boolean(readonly=True)
    report_po_ordered_qty = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_po_ordered_qty_valid = fields.Boolean(readonly=True)
    report_po_received_qty = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_po_received_qty_valid = fields.Boolean(readonly=True)
    report_po_to_receive_qty = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_po_to_receive_qty_valid = fields.Boolean(readonly=True)
    report_qty_to_order = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_qty_to_order_valid = fields.Boolean(readonly=True)
    report_stock_qty = fields.Float(readonly=True, digits='Product Unit of Measure')
    report_stock_qty_valid = fields.Boolean(readonly=True)
    report_unit_cost = fields.Float(readonly=True, digits=(16, 8))
    report_unit_cost_valid = fields.Boolean(readonly=True)
    report_po_ordered_amount = fields.Float(readonly=True, digits=(16, 8))
    report_po_ordered_amount_valid = fields.Boolean(readonly=True)
    report_so_delivered_amount = fields.Float(readonly=True, digits=(16, 8))
    report_so_delivered_amount_valid = fields.Boolean(readonly=True)
    report_stock_amount = fields.Float(readonly=True, digits=(16, 8))
    report_stock_amount_valid = fields.Boolean(readonly=True)

    def action_open_report_purchases(self):
        self.ensure_one()
        return _source_action(self.report_purchase_ids, _('Purchase Orders'))

    @api.depends('source_line_ids', 'source_line_ids.po_line_id', 'source_line_ids.analytic_line_id')
    def _compute_source_counts(self):
        for line in self:
            line.source_count = len(line.source_line_ids)
            line.purchase_line_count = len(line.source_line_ids.mapped('po_line_id'))
            line.analytic_line_count = len(line.source_line_ids.mapped('analytic_line_id'))

    @api.depends('so_delivered_qty', 'so_quantity_valid', 'po_ordered_qty', 'po_ordered_quantity_valid',
                 'po_received_qty', 'po_received_quantity_valid', 'stock_qty', 'stock_quantity_valid', 'unit_cost', 'unit_cost_available')
    def _compute_reference_amounts(self):
        for line in self:
            line.so_delivered_amount, line.so_delivered_amount_valid = quantity_rate_amount(
                line.so_delivered_qty, line.unit_cost, quantity_valid=line.so_quantity_valid,
                rate_valid=line.unit_cost_available,
            )
            line.po_ordered_amount, line.po_ordered_amount_valid = quantity_rate_amount(
                line.po_ordered_qty, line.unit_cost, quantity_valid=line.po_ordered_quantity_valid,
                rate_valid=line.unit_cost_available,
            )
            line.po_received_amount, line.po_received_amount_valid = quantity_rate_amount(
                line.po_received_qty, line.unit_cost, quantity_valid=line.po_received_quantity_valid,
                rate_valid=line.unit_cost_available,
            )
            line.stock_amount, line.stock_amount_valid = quantity_rate_amount(
                line.stock_qty, line.unit_cost, quantity_valid=line.stock_quantity_valid,
                rate_valid=line.unit_cost_available,
            )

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
            'sale_order_id': self.id, 'so_products_only': False,
        })
        return wizard.action_refresh()
