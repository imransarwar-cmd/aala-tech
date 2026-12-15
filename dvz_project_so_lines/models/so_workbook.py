"""Isolated All SO Lines workbook with the Product Summary 19.0.2.4.13 layout."""
import io
from math import fsum

import xlsxwriter


def render_lines_xlsx(lines, currency_name, categories):
    if not lines:
        raise ValueError('There are no sales order product lines to export.')
    if currency_name != 'SAR':
        raise ValueError('Project costing export requires SAR.')
    stream = io.BytesIO()
    book = xlsxwriter.Workbook(stream, {
        'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False,
    })
    head = book.add_format({'bold': True, 'bg_color': '#17365D', 'font_color': 'white', 'text_wrap': True, 'align': 'left', 'valign': 'vcenter'})
    money = book.add_format({'num_format': '"%s "#,##0.00;[Red]"%s "(#,##0.00)' % (currency_name, currency_name), 'align': 'center'})
    qty_format = book.add_format({'num_format': '#,##0.####;[Red](#,##0.####)', 'align': 'center'})
    count_format = book.add_format({'num_format': '0', 'align': 'center'})
    total_format = book.add_format({'bold': True, 'top': 1, 'num_format': '"%s "#,##0.00;[Red]"%s "(#,##0.00)' % (currency_name, currency_name), 'align': 'center'})
    total_qty_format = book.add_format({'bold': True, 'top': 1, 'num_format': '#,##0.####;[Red](#,##0.####)', 'align': 'center'})
    total_count_format = book.add_format({'bold': True, 'top': 1, 'num_format': '0', 'align': 'center'})
    # Reference workbook layout (Project_Costing 12.07.26): keep all 39
    # columns in the original order. Monetary comparisons are formulas,
    # while posted accounting costs remain independently sourced.
    products = book.add_worksheet('All SO Lines')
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
        'Qty Released/\nUsed from Stock', '', 'Unit Cost\nIn SAR',
        'Total Cost\nIn SAR\n(Purchased)', 'Material Cost\nIn SAR\n(Delivered)',
        'Released/Used Stock Cost\nIn SAR', 'Remarks', 'UoM', 'Accounting Qty',
        'Allocated Cost', 'Direct cost', 'Indirect cost', 'Suppliers', 'POs',
        'Bills / Journals', 'Overall Cost\nIn SAR', 'Source entries',
        'Analytic source IDs', 'Quantity notes', 'PO line IDs', 'Journal item IDs',
        'Full PO Qty', 'Full Received Qty',
    ]
    products.write_row(1, 0, product_headers, head)
    for index, line in enumerate(lines, 2):
        values = [
            line.row_number, str(line.date or ''), categories.get(line.category, ''),
            line.dvz_product_code or '', getattr(line, 'dvz_product_description', '') or '',
            line.product_name or '', '', line.report_so_ordered_qty, line.report_so_delivered_qty, None, '',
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
        # Distinguish repeated product names without adding a workbook column.
        so = line.sale_line_id
        products.write_comment(index, 5, '%s / SO line ID %s\n%s' % (
            so.order_id.name, so.id, so.name or ''), {'author': 'All SO Lines', 'width': 320})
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
    products.autofilter(1, 0, len(lines) + 1, len(product_headers) - 1)
    total_row = len(lines) + 2
    products.write(total_row, 5, 'Total', total_format)
    # Only the order lines on this tab belong in these totals.
    for column, letter, field in ((25, 'Z', 'amount'), (26, 'AA', 'direct_cost'),
                                  (27, 'AB', 'indirect_cost'), (31, 'AF', 'amount')):
        products.write_formula(total_row, column, '=SUM(%s3:%s%d)' % (letter, letter, total_row),
                               total_format, fsum(getattr(line, field) for line in lines))
    # Excel SUM formulas total the exact visible source columns.
    report_totals = {7: 'so_ordered_qty', 8: 'so_delivered_qty', 9: 'so_to_deliver_qty',
                     11: 'po_ordered_qty', 12: 'po_received_qty', 13: 'po_to_receive_qty',
                     14: 'qty_to_order', 16: 'stock_qty', 19: 'po_ordered_amount',
                     20: 'so_delivered_amount', 21: 'stock_amount'}
    def report_total(column):
        if column in report_totals:
            name = 'report_' + report_totals[column]
            valid = name + '_valid'
        else:
            name, valid = {24: ('quantity', 'accounting_quantity_valid'),
                           37: ('po_full_ordered_qty', 'po_full_ordered_quantity_valid'),
                           38: ('po_full_received_qty', 'po_full_received_quantity_valid')}[column]
        return fsum(getattr(line, name) for line in lines if getattr(line, valid))
    for column, letter in ((7, 'H'), (8, 'I'), (9, 'J'), (11, 'L'), (12, 'M'),
                           (13, 'N'), (14, 'O'), (16, 'Q'), (24, 'Y'),
                           (37, 'AL'), (38, 'AM')):
        products.write_formula(total_row, column, '=SUM(%s3:%s%d)' % (
            letter, letter, total_row), total_qty_format, report_total(column))
    for column, letter in ((19, 'T'), (20, 'U'), (21, 'V')):
        products.write_formula(total_row, column, '=SUM(%s3:%s%d)' % (
            letter, letter, total_row), total_format, report_total(column))
    # A shared analytic entry may be linked to several SO rows.
    sources = {sid for line in lines for sid in line.source_line_ids.mapped('analytic_line_id').ids}
    products.write_number(total_row, 32, len(sources), total_count_format)
    products.write(total_row + 2, 5, 'PO and delivered reference costs = quantity × PO unit cost (stock rate if no PO). Stock cost uses the latest inward/vendor bill rate. Fixed SAR rates are USD 3.75, EUR 4.05, AED 1.02, GBP 4.75. Overall Cost remains posted accounting cost.')
    products.write(total_row + 3, 5, 'Qty Released/Used from Stock = Purchase Order Qty − SO Delivered Qty. Negative used stock is shown immediately. Positive excess appears only when scoped SOs are locked. This report creates no inventory transfer.')
    book.close()
    return stream.getvalue()
