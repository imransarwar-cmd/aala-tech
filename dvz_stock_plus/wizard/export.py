import base64
import io

from odoo import api, fields, models, _
from odoo.exceptions import UserError
import xlsxwriter
from ..models.config import is_enabled


class DvzPlusExport(models.TransientModel):
    _name = 'dvz.plus.export'
    _description = 'Export Stock Allocation Register to Excel'

    project_id = fields.Many2one('project.project')
    customer_id = fields.Many2one('res.partner')
    product_id = fields.Many2one('product.product')
    source = fields.Selection([('all', 'All'), ('manual', 'Manual'),
                               ('standard', 'Sales Order / Standard')], default='all', required=True)
    status = fields.Selection([('all', 'All'), ('full', 'Fully Reserved'),
                               ('partial', 'Partially Reserved'), ('short', 'Shortage'),
                               ('held', 'Held'), ('delivered', 'Delivered')], default='all', required=True)
    include_cancelled = fields.Boolean(default=False)
    file_data = fields.Binary(readonly=True)
    file_name = fields.Char(readonly=True)

    def action_export(self):
        self.ensure_one()
        if not is_enabled(self.env, 'excel', True):
            raise UserError(_('Excel export is disabled in Inventory settings.'))
        domain = [('product_uom_qty', '>', 0), '|',
                  ('picking_type_id.code', 'in', ['outgoing', 'internal']),
                  ('dvz_reserve_id', '!=', False)]
        if not self.include_cancelled:
            domain.append(('state', '!=', 'cancel'))
        if self.project_id:
            domain.append(('dvz_project_id', '=', self.project_id.id))
        if self.customer_id:
            domain.append(('dvz_report_customer_id', '=', self.customer_id.id))
        if self.product_id:
            domain.append(('product_id', '=', self.product_id.id))
        if self.source != 'all':
            domain.append(('dvz_reservation_kind', '=', self.source))
        if self.status != 'all':
            domain.append(('dvz_report_status', '=', self.status))
        moves = self.env['stock.move'].search(domain, order='date desc, id desc', limit=10001)
        if len(moves) > 10000:
            raise UserError(_('More than 10,000 results. Narrow the project or customer filters.'))
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = workbook.add_worksheet('Stock Allocation')
        header_fmt = workbook.add_format({'bold': True, 'bg_color': '#19334F', 'font_color': 'white'})
        num_fmt = workbook.add_format({'num_format': '#,##0.00'})
        headings = ['Reference', 'SO', 'Project', 'Customer', 'Product', 'SKU', 'Type',
                    'Demand', 'Reserved', 'Delivered', 'Unreserved', 'UoM', 'Status',
                    'Warehouse Location', 'Transfer', 'Hold', 'Last Release', 'Scheduled Date']
        for col, value in enumerate(headings):
            sheet.write(0, col, value, header_fmt)
        for idx, move in enumerate(moves, start=1):
            values = [move.reference or '', move.dvz_plus_so_id.name or '',
                move.dvz_project_id.display_name or '', move.dvz_report_customer_id.display_name or '',
                move.product_id.display_name or '', move.product_id.default_code or '',
                move.dvz_reservation_kind or '', move.product_uom_qty,
                move.dvz_current_reserved_qty, move.dvz_delivered_qty,
                max(0.0, move.product_uom_qty - move.quantity) if move.state != 'done' else 0.0,
                move.product_uom.name or '', move.dvz_report_status or '',
                move.location_id.complete_name or '', move.picking_id.name or '',
                'Yes' if move.dvz_release_hold else 'No', move.dvz_release_reference or '',
                str(move.date or '')]
            for col, value in enumerate(values):
                if isinstance(value, (int, float)):
                    sheet.write_number(idx, col, value, num_fmt)
                else:
                    sheet.write_string(idx, col, str(value))
        sheet.freeze_panes(1, 0)
        sheet.autofilter(0, 0, len(moves), len(headings)-1)
        sheet.set_column(0, 6, 22)
        sheet.set_column(7, 10, 13)
        sheet.set_column(11, 17, 22)
        workbook.close()
        self.write({'file_name': 'dvz_stock_allocation.xlsx',
                    'file_data': base64.b64encode(output.getvalue())})
        return {'type': 'ir.actions.act_window', 'res_model': self._name,
                'res_id': self.id, 'view_mode': 'form', 'target': 'new'}
