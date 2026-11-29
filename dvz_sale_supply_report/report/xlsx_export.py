"""KAYAN two-section Excel export; one row per sale line."""
from io import BytesIO
from math import ceil
import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell


def build_sale_supply_xlsx(rows, metadata):
    refs = sorted({ref for row in rows for ref in row.get('deliveries', {})})
    if len(refs) > 16375:
        raise ValueError('Too many delivery references for Excel; select fewer orders.')
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False})
    workbook.set_properties({'title': 'Sales Report', 'author': metadata.get('company_name', '')})
    ws = workbook.add_worksheet('Sales Report')
    ws.hide_gridlines(2)
    group = workbook.add_format({'bold': True, 'align': 'center', 'valign': 'vcenter', 'border': 1})
    header = workbook.add_format({'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#173A5E', 'text_wrap': True, 'align': 'center', 'valign': 'vcenter'})
    end = 7 + len(refs)
    ws.merge_range(0, 0, 0, 4, 'As per Odoo Summary', group)
    ws.merge_range(0, 6, 0, end + 1, 'As Per Actual', group)
    headers = ['SO', 'Product Name', 'Order Qty', 'Delivered Qty', 'Used from Stock', '', 'Order Qty'] + refs + ['Delivered Qty', 'Used from Stock']
    for c, title in enumerate(headers):
        ws.set_column(c, c, 20 if c == 0 else 55 if c == 1 else 4 if c == 5 else 18)
        if title:
            ws.write_string(1, c, title, header)
    ws.set_row(0, 24)
    ws.set_row(1, 32)
    formats = {}
    for parity in (0, 1):
        base = {'bg_color': '#FFFFFF' if parity == 0 else '#F0F5FA', 'valign': 'vcenter', 'bottom': 1, 'bottom_color': '#E0E7EF'}
        formats[parity] = (workbook.add_format({**base, 'text_wrap': True}), workbook.add_format({**base, 'num_format': '#,##0.###;[Red](#,##0.###);0', 'align': 'right'}))
    for r, row in enumerate(rows, 2):
        text, num = formats[(r-2)%2]
        ws.set_row(r, min(120, max(28, 15 * ceil(len(str(row.get('product', ''))) / 50) + 8)))
        for c, key in enumerate(('order', 'product', 'ordered', 'delivered', 'stock_used')):
            value = row.get(key)
            if c < 2:
                ws.write_string(r, c, str(value or '')[:32767], text)
            elif value is not None:
                ws.write_number(r, c, float(value), num)
        deliveries = row.get('deliveries', {})
        for c, value in [(6, row.get('actual_ordered')), (end+1, row.get('actual_stock_used'))] + [(7+i, deliveries.get(ref)) for i, ref in enumerate(refs)]:
            if value is None:
                ws.write_blank(r, c, None, num)
            else:
                ws.write_number(r, c, float(value), num)
        if refs:
            formula = '=SUM(%s:%s)' % (xl_rowcol_to_cell(r, 7), xl_rowcol_to_cell(r, end-1))
        else:
            formula = '=0'
        ws.write_formula(r, end, formula, num, sum(deliveries.values()))
        if abs(sum(deliveries.values()) - (row.get('delivered') or 0)) > 1e-6:
            ws.write_comment(r, end, 'Transfer total differs from Odoo delivered quantity; review service/manual deliveries or transfer history.')
    ws.write_comment(1, 6, 'Editable actual order quantity. Blank until independently confirmed.')
    ws.write_comment(1, end+1, 'Confirmed stock source only; blank if not independently established. Editable.')
    ws.autofilter(1, 0, len(rows)+1, end+1)
    ws.freeze_panes(2, 2)
    ws.repeat_rows(0, 1)
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    ws.print_area(0, 0, len(rows)+1, end+1)
    workbook.close()
    return output.getvalue()
