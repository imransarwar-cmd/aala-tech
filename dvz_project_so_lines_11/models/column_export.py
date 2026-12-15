"""Allow-listed All SO Lines export. No unselected columns or supporting tabs."""
from io import BytesIO
from math import fsum

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name


# Key, Excel heading, display type, and width. The order is independent of
# check-box click order and the user's optional columns in the Odoo list.
COLUMNS = (
    ('row_number', 'No.', 'integer', 8),
    ('order_ref', 'Sales Order', 'text', 18),
    ('order_position', 'SO Line No.', 'integer', 14),
    ('date', 'Date', 'text', 15),
    ('category', 'Category', 'text', 20),
    ('dvz_product_code', 'Product Code', 'text', 23),
    ('dvz_product_description', 'Product Description', 'text', 36),
    ('product_name', 'Description', 'text', 40),
    ('order_description', 'SO Description', 'text', 48),
    ('report_so_ordered_qty', 'Sale Order Qty', 'qty', 17),
    ('report_so_delivered_qty', 'SO Delivered Qty', 'qty', 18),
    ('report_so_to_deliver_qty', 'SO Qty to be delivered', 'qty', 20),
    ('report_po_ordered_qty', 'Purchase Order Qty', 'qty', 20),
    ('report_po_received_qty', 'PO Received Qty', 'qty', 19),
    ('report_po_to_receive_qty', 'PO Qty to be Received', 'qty', 21),
    ('report_qty_to_order', 'Qty to be Ordered', 'qty', 20),
    ('report_stock_qty', 'Qty Released/Used from Stock', 'qty', 23),
    ('report_unit_cost', 'Unit Cost In SAR', 'rate', 20),
    ('report_po_ordered_amount', 'Total Cost In SAR (Purchased)', 'money', 24),
    ('report_so_delivered_amount', 'Material Cost In SAR (Delivered)', 'money', 24),
    ('report_stock_amount', 'Released/Used Stock Cost In SAR', 'money', 24),
    ('report_warning', 'Remarks', 'text', 46),
    ('uom_id', 'UoM', 'text', 14),
    ('quantity', 'Accounting Qty', 'qty', 18),
    ('allocated_cost', 'Allocated Cost', 'money', 22),
    ('direct_cost', 'Direct cost', 'money', 21),
    ('indirect_cost', 'Indirect cost', 'money', 21),
    ('partner_ids', 'Suppliers', 'text', 29),
    ('report_purchase_ids', 'POs', 'text', 24),
    ('move_ids', 'Bills / Journals', 'text', 28),
    ('amount', 'Overall Cost In SAR', 'money', 23),
    ('source_count', 'Source entries', 'count', 15),
    ('analytic_refs', 'Analytic source IDs', 'text', 22),
    ('quantity_warning', 'Quantity notes', 'text', 36),
    ('purchase_refs', 'PO line IDs', 'text', 22),
    ('journal_refs', 'Journal item IDs', 'text', 22),
    ('po_full_ordered_qty', 'Full PO Qty', 'qty', 18),
    ('po_full_received_qty', 'Full Received Qty', 'qty', 20),
    ('delivery_refs', 'SO Lines', 'text', 32),
    ('receipt_stock_qty', 'Stock Qty', 'qty', 16),
    ('po_received_amount', 'Receipt Amount', 'money', 22),
    ('description', 'Source Description', 'text', 42),
    ('expense_account_id', 'Expense Account (no product)', 'text', 27),
)
COLUMN_KEYS = tuple(item[0] for item in COLUMNS)
VALIDITY = {
    'quantity': 'accounting_quantity_valid',
    'po_full_ordered_qty': 'po_full_ordered_quantity_valid',
    'po_full_received_qty': 'po_full_received_quantity_valid',
    'receipt_stock_qty': 'receipt_stock_qty_valid',
    'po_received_amount': 'po_received_amount_valid',
}
SOURCES = {
    'analytic_refs': 'analytic_line_id',
    'purchase_refs': 'po_line_id',
    'journal_refs': 'journal_item_id',
}


def selected_columns(keys):
    requested = set(keys)
    if not requested or requested.difference(COLUMN_KEYS):
        raise ValueError('Select at least one available column.')
    return [col for col in COLUMNS if col[0] in requested]


def cell_value(line, key, categories):
    if key == 'order_ref':
        return line.sale_line_id.order_id.name
    if key == 'order_position':
        return line.sale_line_id.dvz_pdc_number
    if key == 'order_description':
        return line.sale_line_id.name
    if key == 'delivery_refs':
        return line.sale_line_id.dvz_pdc_delivery_refs
    if key == 'date':
        return str(line.date or '')
    if key == 'category':
        return categories.get(line.category, '')
    if key == 'uom_id':
        return line.uom_id.name
    if key == 'allocated_cost':
        return line.amount
    if key == 'expense_account_id':
        return line.expense_account_id.display_name if line.expense_account_id else ''
    if key in ('partner_ids', 'report_purchase_ids', 'move_ids'):
        return ', '.join(getattr(line, key).mapped('display_name' if key == 'partner_ids' else 'name'))
    if key in SOURCES:
        return ', '.join(map(str, line.source_line_ids.mapped(SOURCES[key]).ids))
    flag = VALIDITY.get(key)
    if key.startswith('report_') and key != 'report_warning':
        flag = key + '_valid'
    if flag and not getattr(line, flag):
        return None
    return getattr(line, key)


def render_selected_xlsx(lines, currency_name, categories, keys):
    columns = selected_columns(keys)
    if not lines or currency_name != 'SAR':
        raise ValueError('The export requires sales order lines and a SAR company.')
    out = BytesIO()
    book = xlsxwriter.Workbook(out, {
        'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False,
    })
    sheet = book.add_worksheet('All SO Lines')
    sheet.freeze_panes(1, 0)
    sheet.set_row(0, 44)
    sheet.hide_gridlines(2)
    header = book.add_format(dict(bold=True, bg_color='#17365D', font_color='white',
                                  text_wrap=True, align='left', valign='vcenter'))
    money = '"SAR "#,##0.00;[Red]"SAR "(#,##0.00)'
    fmt = {'qty': '#,##0.####;[Red](#,##0.####)', 'money': money,
           'rate': money, 'integer': '0', 'count': '0', 'text': '@'}
    styles = {}
    for kind, number_format in fmt.items():
        for variant, color in enumerate(('FFFFFF', 'F0F5FA', 'DCEAF6')):
            styles[kind, variant] = book.add_format(dict(
                num_format=number_format, bg_color='#' + color, bold=variant == 2,
                align='left' if kind == 'text' else 'right', valign='vcenter',
                text_wrap=kind == 'text', top=1 if variant == 2 else 0,
            ))
    for col, (_, label, _, width) in enumerate(columns):
        sheet.set_column(col, col, width)
        sheet.write_string(0, col, label, header)
    totals = [[] for _ in columns]
    for idx, line in enumerate(lines, 1):
        for col, (key, _, kind, _) in enumerate(columns):
            value = cell_value(line, key, categories)
            style = styles[kind, (idx - 1) % 2]
            if value is None or (kind == 'text' and not value):
                sheet.write_blank(idx, col, None, style)
            elif kind == 'text':
                sheet.write_string(idx, col, str(value), style)
            else:
                sheet.write_number(idx, col, value, style)
                if kind in ('qty', 'money'):
                    totals[col].append(value)
    sheet.autofilter(0, 0, len(lines), len(columns) - 1)
    # Per-row calculations are actual report values, so no omitted inputs are
    # ever written. Footers reference only the selected columns in this sheet.
    if any(kind in ('qty', 'money', 'count') for _, _, kind, _ in columns):
        end = len(lines) + 1
        labelled = False
        for j, (_, _, kind, _) in enumerate(columns):
            style = styles[kind, 2]
            if kind in ('qty', 'money') and totals[j]:
                letter = xl_col_to_name(j)
                sheet.write_formula(end, j, '=SUM(%s2:%s%d)' % (letter, letter, end),
                                    style, fsum(totals[j]))
            elif kind == 'count':
                unique = {sid for line in lines for sid in line.source_line_ids.mapped('analytic_line_id').ids}
                sheet.write_number(end, j, len(unique), style)
            elif kind == 'text' and not labelled:
                sheet.write_string(end, j, 'Total', style)
                labelled = True
            else:
                sheet.write_blank(end, j, None, style)
    book.close()
    return out.getvalue()
