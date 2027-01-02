"""Export Stock report values using the exact live search scope."""
import base64
import io
from collections import defaultdict
from urllib.parse import urlencode

import xlsxwriter

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from .stock import METHODS, METHOD_FIELD, REPORT_VALUE_FIELD

GROUP_FIELDS = {
    'dvz_product_department_id': ('Department', 'dvz_product_department_id'),
    'dvz_product_system_id': ('System', 'dvz_product_system_id'),
    'dvz_product_brand_id': ('Brand', 'dvz_product_brand_id'),
    'categ_id': ('Product Category', 'categ_id'),
    'uom_id': ('Unit of Measure', 'uom_id'),
    METHOD_FIELD: ('Costing Method', 'cost_method'),
    'cost_method': ('Costing Method', 'cost_method'),
    'lot_valuated': ('Valuation by Lot/Serial', 'lot_valuated'),
}
DEFAULT_GROUPS = ['dvz_product_department_id', 'dvz_product_system_id', 'dvz_product_brand_id']
M2O_FIELDS = {'dvz_product_department_id', 'dvz_product_system_id', 'dvz_product_brand_id',
              'categ_id', 'uom_id'}


def group_key(row, field):
    name, source = GROUP_FIELDS[field]
    value = row[source]
    if source in M2O_FIELDS:
        return (value[0], value[1]) if value else (False, 'Unclassified')
    if source == 'cost_method':
        return (value, dict(METHODS).get(value, 'Not configured'))
    return (bool(value), 'Yes' if value else 'No')


def grouped_values(rows, grouping):
    """Aggregate nested group paths, preserving identity for duplicate names."""
    groups = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for row in rows:
        path = []
        for field in grouping:
            path.append(group_key(row, field))
            subtotal = groups[tuple(path)]
            subtotal[0] += 1
            subtotal[1] += row[REPORT_VALUE_FIELD]
            subtotal[2] += row.get('dvz_po_average') or 0.0
            subtotal[3] += row['total_value']
    return groups


def valuation_workbook(rows, grouping, *, currency, company, company_scope,
                       warehouse, at_date, generated_at, skipped_groups=(), include_purchase=True):
    """Create details + nested group summary; intentionally never add mixed UoMs."""
    include_purchase = include_purchase and not at_date
    stream = io.BytesIO()
    wb = xlsxwriter.Workbook(stream, {'in_memory': True,
                                      'strings_to_formulas': False, 'strings_to_urls': False})
    header = wb.add_format({'bold': True, 'bg_color': '#17365D', 'font_color': '#FFFFFF'})
    amount = wb.add_format({'num_format': '#,##0.00######'})
    subtotal = wb.add_format({'bold': True, 'num_format': '#,##0.00######', 'top': 1})
    ws = wb.add_worksheet('Stock Valuation')
    headers = ['Department', 'System', 'Brand', 'Product Code', 'Product',
               'Product Category', 'Costing Method', 'Avg. Cost', 'On Hand', 'Total Value',
               'Unit', 'Reserved Qty', 'Free to Use', 'Incoming', 'Outgoing', 'Forecasted',
               'Native Unit Cost', 'Native Valuation', 'Currency', 'Valuation by Lot/Serial']
    ws.write_row(0, 0, headers, header)

    def display(row, field):
        return row[field][1] if row[field] else ''

    for i, row in enumerate(rows, 1):
        current = [None] * 5 if at_date else [
            row['qty_available'] - row['free_qty'], row['free_qty'],
            row['incoming_qty'], row['outgoing_qty'], row['virtual_available']]
        displayed_cost = row['avg_cost'] if at_date else row.get('dvz_po_average')
        ws.write_row(i, 0, [
            display(row, 'dvz_product_department_id'), display(row, 'dvz_product_system_id'),
            display(row, 'dvz_product_brand_id'), row['default_code'] or '', row['display_name'],
            display(row, 'categ_id'), dict(METHODS).get(row['cost_method'], ''),
            displayed_cost, row['qty_available'], row[REPORT_VALUE_FIELD], display(row, 'uom_id'),
            *current, row['avg_cost'], row['total_value'], currency,
            'Yes' if row['lot_valuated'] else 'No',
        ])
        for j, val in [(7, displayed_cost), (8, row['qty_available']),
                       (9, row[REPORT_VALUE_FIELD]), (16, row['avg_cost']),
                       (17, row['total_value'])]:
            if val is not None:
                ws.write_number(i, j, val, amount)
        for j, val in enumerate(current, 11):
            if val is not None:
                ws.write_number(i, j, val, amount)
    final = len(rows) + 1
    grand_total = sum(row[REPORT_VALUE_FIELD] for row in rows)
    native_total = sum(row['total_value'] for row in rows)
    po_avg_sum = sum(row.get('dvz_po_average') or 0.0 for row in rows)
    ws.write(final, 6, 'TOTAL VALUE', header)
    if include_purchase:
        ws.write_number(final, 7, po_avg_sum, subtotal)
    ws.write_number(final, 9, grand_total, subtotal)
    ws.write_number(final, 17, native_total, subtotal)
    ws.write(final, 18, currency)
    ws.freeze_panes(1, 5)
    ws.autofilter(0, 0, len(rows), len(headers) - 1)
    ws.set_column(0, len(headers) - 1, 19)
    ws.set_column(4, 4, 46)
    ws.set_column(6, 6, 24)

    summary = wb.add_worksheet('Group Summary')
    labels = [GROUP_FIELDS[g][0] for g in grouping]
    summary.write_row(0, 0, ['Level', *labels, 'Products', 'Total Value', 'Currency',
                             'Sum of Avg. Cost', 'Native Valuation'], header)
    groups = grouped_values(rows, grouping)
    sorted_paths = sorted(groups, key=lambda path: tuple(str(label).casefold() for _, label in path))
    for i, path in enumerate(sorted_paths, 1):
        count, value, po_sum, native_value = groups[path]
        cells = [label for _, label in path] + [''] * (len(grouping) - len(path))
        summary.write_row(i, 0, [len(path), *cells, count, value, currency,
                                 po_sum if include_purchase else None, native_value])
        summary.write_number(i, len(grouping) + 2, value, amount)
        if include_purchase:
            summary.write_number(i, len(grouping) + 4, po_sum, amount)
        summary.write_number(i, len(grouping) + 5, native_value, amount)
        # Nested subtotals can be collapsed with the standard Excel outline.
        summary.set_row(i, None, None, {'level': min(len(path) - 1, 7)})
    final = len(sorted_paths) + 1
    summary.write(final, 0, 'TOTAL VALUE', header)
    summary.write_number(final, len(grouping) + 2, grand_total, subtotal)
    summary.write(final, len(grouping) + 3, currency)
    if include_purchase:
        summary.write_number(final, len(grouping) + 4, po_avg_sum, subtotal)
    summary.write_number(final, len(grouping) + 5, native_total, subtotal)
    summary.freeze_panes(1, 1)
    summary.set_column(0, 0, 17)
    summary.set_column(1, len(grouping), 29)
    summary.set_column(len(grouping) + 1, len(grouping) + 5, 24)
    summary.outline_settings(symbols_below=False)

    info = wb.add_worksheet('Report Information')
    info.set_column(0, 0, 27)
    info.set_column(1, 1, 115)
    for i, entry in enumerate([
        ('Company', company), ('Active companies', company_scope), ('Currency', currency),
        ('Warehouse scope', warehouse), ('Inventory at Date (UTC)', str(at_date or 'Current Stock')),
        ('Exported at (UTC)', str(generated_at)), ('Grouping', ' > '.join(labels)),
        ('Unsupported groupings', ', '.join(skipped_groups) or 'None'),
        ('Method', 'Current Total Value = displayed purchase Avg. Cost × native On Hand; historical Total Value = native date-context valuation.'),
        ('Historical stock', 'Reserved/free/incoming/outgoing/forecast quantities are blank when Inventory at Date is active.'),
        ('Scope', 'Selected rows, or all matching products if no selection. Native value uses the selected company currency.'),
        ('Group totals', 'Nested parent and child subtotals describe the same inventory. Do not add across levels.'),
        ('Quantity', 'Mixed quantities and native unit costs are not added across products or units. Sum of Avg. Cost is the requested reference sum, not a valuation.'),
        ('Purchase average', 'Current Avg. Cost uses the existing purchase average; historical Avg. Cost uses native historical unit valuation. Native Valuation is separate and unchanged.'),
        ('Multi-company caution', 'Current report estimates use the active company purchase average and the report-scope quantity. Select one company before valuing inventory.'),
        ('Purchase scope', 'Existing quantity-weighted purchase average uses fully received PO lines accessible to the user; it is not native Odoo AVCO or FIFO.'),

        ('Accounting', 'Inventory valuation is not the posted General Ledger balance. Use native Accounting Inventory Valuation for reconciliation.'),
        ('Warehouse/ownership', 'Native Stock context and native valuation scope apply; company-wide valuation is the appropriate reconciliation basis.'),
    ]):
        info.write_row(i, 0, entry)
    wb.close()
    return stream.getvalue()


class StockValuationExport(models.Model):
    _inherit = 'product.product'

    @api.model
    def dvz_export_native_stock_valuation(self, domain, grouping=None, selected_ids=None):
        """Read the native live stock report; use the existing wizard only as a
        temporary file holder. No custom valuation wizard or model is needed.
        """
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(_('Inventory manager access is required.'))
        if not isinstance(domain, (list, tuple)):
            raise UserError(_('Invalid Stock report filter.'))
        # Reading env.companies enforces the allowed-company context; use the
        # same native company scope and currency, not a new company default.
        companies = self.env.companies
        company = self.env.company
        scope = Domain(domain) & Domain('is_storable', '=', True)
        if selected_ids is not None:
            if not isinstance(selected_ids, (tuple, list)) or not all(
                    isinstance(i, int) and not isinstance(i, bool) for i in selected_ids):
                raise UserError(_('Invalid product selection.'))
            scope &= Domain('id', 'in', selected_ids)
        products = self.search(scope, order='default_code,id')
        if len(products) > 150000:
            raise UserError(_('Filter the Stock report to fewer than 150,000 products for Excel export.'))
        at_date = self.env.context.get('to_date')
        fields_to_read = ['default_code', 'display_name', 'dvz_product_department_id',
                          'dvz_product_system_id', 'dvz_product_brand_id', 'categ_id', 'uom_id',
                          'cost_method', 'lot_valuated', 'qty_available', 'avg_cost', 'total_value',
                          REPORT_VALUE_FIELD]
        if not at_date:
            fields_to_read += ['free_qty', 'incoming_qty', 'outgoing_qty', 'virtual_available']
        include_purchase = not at_date
        if include_purchase:
            fields_to_read += ['dvz_po_average']
        rows = []
        for start in range(0, len(products), 500):
            rows.extend(products[start:start + 500].read(fields_to_read))
        requested = grouping if isinstance(grouping, (list, tuple)) else []
        groups = []
        skipped = []
        for entry in requested:
            if not isinstance(entry, str):
                continue
            field = entry.split(':', 1)[0]
            if field in GROUP_FIELDS:
                if field not in groups:
                    groups.append(field)
            else:
                skipped.append(field)
        groups = groups or DEFAULT_GROUPS
        # Stock report's warehouse search panel controls native scope; record
        # the selected identifier, and use the unmodified stock context.
        warehouse = self.env.context.get('warehouse_id') or _('All warehouses')
        if isinstance(warehouse, int) and not isinstance(warehouse, bool):
            name = self.env['stock.warehouse'].browse(warehouse).exists()
            warehouse = name.display_name if name else str(warehouse)
        generated = fields.Datetime.now()
        content = valuation_workbook(
            rows, groups, currency=company.currency_id.name,
            company=company.display_name, company_scope=', '.join(companies.mapped('display_name')),
            warehouse=str(warehouse), at_date=at_date, generated_at=generated,
            skipped_groups=skipped, include_purchase=include_purchase)
        wizard = self.env['dvz.stock.valuation.wizard'].create({
            'company_id': company.id,
            'date_to': fields.Date.context_today(self),
            'file_data': base64.b64encode(content),
            'file_name': 'stock_valuation_%s.xlsx' % generated.strftime('%Y%m%d_%H%M%S'),
        })
        return {'type': 'ir.actions.act_url', 'target': 'self',
                'url': '/web/content?' + urlencode({
                    'model': wizard._name, 'id': wizard.id, 'field': 'file_data',
                    'filename_field': 'file_name', 'download': 'true',
                })}
