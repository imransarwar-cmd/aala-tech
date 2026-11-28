import base64
import io
from collections import defaultdict
import xlsxwriter
from odoo import fields, models, _, api
from odoo.exceptions import UserError
from xlsxwriter.utility import xl_rowcol_to_cell


class InventoryReportWizard(models.TransientModel):
    _name = 'dvz.inventory.report.wizard'
    _description = 'Inventory Report Export'

    company_id = fields.Many2one('res.company', required=True, default=lambda s: s.env.company)
    faulty_location_ids = fields.Many2many('stock.location', string='Faulty Material Locations', domain="[('usage', '=', 'internal'), '|', ('company_id', '=', False), ('company_id', '=', company_id)]", help='Select internal locations used for faulty material. Quantities remain part of on-hand stock.')
    include_zero = fields.Boolean('Include products without stock', default=False)
    department_scope = fields.Selection([('all', 'All'), ('selected', 'Selected')], default='all', required=True, string='Departments', help='All includes every department, including unclassified products. Selected limits the report to the chosen departments.')
    department_ids = fields.Many2many('dvz.product.department', relation='dvz_inv_report_department_v2_rel', column1='wizard_id', column2='department_id', string='Select Departments', help='Choose one or more existing departments.')
    system_scope = fields.Selection([('all', 'All'), ('selected', 'Selected')], default='all', required=True, string='Systems', help='All includes every system within the selected departments, including products without a system.')
    system_ids = fields.Many2many('dvz.product.system', relation='dvz_inv_report_system_v2_rel', column1='wizard_id', column2='system_id', string='Select Systems', help='Choose one or more systems. Available systems follow the department selection.')
    brand_scope = fields.Selection([('all', 'All'), ('selected', 'Selected')], default='all', required=True, string='Brands', help='All includes all brands and unclassified brands. Selected limits the report to chosen brands.')
    brand_ids = fields.Many2many('dvz.product.brand', relation='dvz_inv_report_brand_v2_rel', column1='wizard_id', column2='brand_id', string='Select Brands', help='Choose one or more brands.')
    product_scope = fields.Selection([('all', 'All'), ('selected', 'Selected')], default='all', required=True, string='Products', help='All includes every product matching the other filters. Selected further limits the report to chosen products.')
    source_domain = fields.Json(readonly=True, default=lambda self: self.env.context.get('active_domain') if self.env.context.get('active_model') == 'product.product' else None)
    use_stock_filters = fields.Boolean('Use Stock screen filters', default=False, help='Apply the product search domain received from the Stock report. Quantities still cover all internal locations of the selected company.')
    product_ids = fields.Many2many('product.product', string='Specific Products', domain="[('is_storable', '=', True)]", help='Choose one or more storable products. All active filters are combined.')
    file_data = fields.Binary(readonly=True, attachment=False)
    file_name = fields.Char(readonly=True)

    @api.onchange('department_scope', 'department_ids')
    def _onchange_department_selection(self):
        if self.department_scope == 'selected' and self.department_ids:
            self.system_ids = self.system_ids.filtered(lambda system: system.department_id in self.department_ids)

    @api.onchange('company_id', 'faulty_location_ids', 'include_zero', 'use_stock_filters',
                  'department_scope', 'department_ids', 'system_scope', 'system_ids',
                  'brand_scope', 'brand_ids', 'product_scope', 'product_ids')
    def _onchange_export_filters(self):
        self.file_data = False
        self.file_name = False

    def _classification_domain(self):
        domain = []
        for scope, selection, field, label in (
            ('department_scope', 'department_ids', 'dvz_product_department_id', _('departments')),
            ('system_scope', 'system_ids', 'dvz_product_system_id', _('systems')),
            ('brand_scope', 'brand_ids', 'dvz_product_brand_id', _('brands')),
            ('product_scope', 'product_ids', 'id', _('products')),
        ):
            if self[scope] == 'selected':
                if not self[selection]:
                    raise UserError(_('Select at least one of the %s, or choose All.') % label)
                domain.append((field, 'in', self[selection].ids))
        if self.department_scope == 'selected' and self.system_scope == 'selected':
            if self.system_ids.filtered(lambda system: system.department_id not in self.department_ids):
                raise UserError(_('Selected systems must belong to the selected departments.'))
        return domain

    def _label(self, product, candidates):
        for record in (product, product.product_tmpl_id):
            for name in candidates:
                if name not in record._fields:
                    continue
                field = record._fields[name]
                value = record[name]
                if field.type in ('many2one', 'many2many', 'one2many'):
                    if value:
                        return ', '.join(value.mapped('display_name'))
                elif field.type in ('char', 'text', 'selection') and value:
                    return str(value)
        return ''

    def action_export(self):
        self.ensure_one()
        if self.company_id not in self.env.companies:
            raise UserError(_('Select an allowed company.'))
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only inventory managers can export the landed cost report.'))
        company = self.company_id
        env = self.with_company(company).env
        Quant = env['stock.quant']
        Product = env['product.product']
        product_domain = [('is_storable', '=', True), ('company_id', 'in', [False, company.id])]
        if self.use_stock_filters and self.source_domain:
            from odoo.osv import expression
            product_domain = expression.AND([product_domain, self.source_domain])
        product_domain += self._classification_domain()
        allowed_products = Product.search(product_domain)
        onhand, reserved, faulty = defaultdict(float), defaultdict(float), defaultdict(float)
        domain = [('company_id', '=', company.id), ('location_id.usage', '=', 'internal'), ('product_id', 'in', allowed_products.ids)]
        for product, qty, res in Quant._read_group(domain, ['product_id'], ['quantity:sum', 'reserved_quantity:sum']):
            onhand[product.id] = qty or 0.0
            reserved[product.id] = res or 0.0
        if self.faulty_location_ids:
            for product, qty in Quant._read_group(domain + [('location_id', 'child_of', self.faulty_location_ids.ids)], ['product_id'], ['quantity:sum']):
                faulty[product.id] = qty or 0.0
        products = allowed_products.filtered(lambda p: self.include_zero or onhand[p.id] or reserved[p.id] or faulty[p.id]).sorted(key=lambda p: (p.default_code or '', p.id))
        if len(products) > 1048575:
            raise UserError(_('Too many products for a single Excel worksheet.'))
        # Historical weighted PO receipt cost, plus posted landed charges.
        # Read only: stock managers can export costs for the selected company.
        receipts = env['stock.move'].sudo().search([
            ('company_id', '=', company.id), ('state', '=', 'done'),
            ('purchase_line_id', '!=', False), ('location_id.usage', '=', 'supplier'),
            ('location_dest_id.usage', '=', 'internal'), ('product_id', 'in', products.ids)])
        landed = defaultdict(float)
        if 'stock.valuation.adjustment.lines' in env:
            adjustments = env['stock.valuation.adjustment.lines'].sudo().search([
                ('move_id', 'in', receipts.ids), ('cost_id.state', '=', 'done')])
            for adjustment in adjustments:
                landed[adjustment.move_id.id] += adjustment.additional_landed_cost
        purchase_qty, purchase_value = defaultdict(float), defaultdict(float)
        for move in receipts:
            po = move.purchase_line_id
            qty = move.product_uom._compute_quantity(move.quantity, move.product_id.uom_id, round=False)
            if qty <= 0 or not po.product_qty:
                continue
            # Untaxed discounted PO subtotal, converted to stock UoM and company currency.
            po_qty = po.product_uom_id._compute_quantity(po.product_qty, move.product_id.uom_id, round=False)
            if not po_qty:
                continue
            amount = po.currency_id._convert(po.price_subtotal / po_qty * qty, to_currency=company.currency_id, company=company, date=fields.Date.to_date(move.date), round=False)
            purchase_qty[move.product_id.id] += qty
            purchase_value[move.product_id.id] += amount + landed[move.id]
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {'strings_to_formulas': False, 'strings_to_urls': False})
        sheet = book.add_worksheet('Inventory Report')
        header = book.add_format({'bold': True, 'bg_color': '#D9E2F3', 'border': 1, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True})
        txt = book.add_format({'border': 1})
        num = book.add_format({'border': 1, 'num_format': '#,##0.00##'})
        money = book.add_format({'border': 1, 'num_format': '#,##0.00'})
        total, available, unit, value, bad = 6, 7, 8, 9, 10
        titles = ['Department', 'System', 'Brand', 'Product Code', 'Product Description', 'On Hand Qty', 'Reserved Qty', 'Available Qty', 'Average Unit Cost (Landed)', 'Total Cost (Landed)', 'Faulty Material Qty']
        for c, title in enumerate(titles):
            sheet.write(0, c, title, header)
        sheet.set_row(0, 36)
        sheet.set_column(0, 3, 20); sheet.set_column(4, 4, 48); sheet.set_column(5, bad, 19)
        sheet.freeze_panes(1, 5)
        sheet.autofilter(0, 0, len(products), bad)
        for row, product in enumerate(products, 1):
            pid = product.id
            for c, name in enumerate(('dvz_product_department_id', 'dvz_product_system_id', 'dvz_product_brand_id')):
                sheet.write(row, c, product.product_tmpl_id[name].display_name or '', txt)
            sheet.write(row, 3, product.default_code or '', txt)
            sheet.write(row, 4, product.name or '', txt)
            sheet.write_number(row, 5, onhand[pid], num)
            sheet.write_number(row, total, reserved[pid], num)
            cell = lambda c: xl_rowcol_to_cell(row, c)
            sheet.write_formula(row, available, '=%s-%s' % (cell(5), cell(total)), num, onhand[pid]-reserved[pid])
            if purchase_qty[pid]:
                cost = purchase_value[pid] / purchase_qty[pid]
                sheet.write_number(row, unit, cost, money)
                sheet.write_formula(row, value, '=%s*%s' % (cell(5), cell(unit)), money, onhand[pid]*cost)
            else:
                sheet.write_blank(row, unit, None, money)
                sheet.write_blank(row, value, None, money)
            sheet.write_number(row, bad, faulty[pid], num)
        sheet.set_landscape(); sheet.fit_to_pages(1, 0); sheet.repeat_rows(0, 0)
        info = book.add_worksheet('Report Notes')
        info.set_column(0, 0, 110)
        for row, message in enumerate([
            'Company: ' + company.name + ' | Currency: ' + company.currency_id.name,
            'Current internal stock across all company warehouses; quantities in product stock UoM.',
            'Product filters: ' + '; '.join(label + ': ' + ('All' if self[scope] == 'all' else ', '.join(self[selection].mapped('display_name'))) for label, scope, selection in [('Departments', 'department_scope', 'department_ids'), ('Systems', 'system_scope', 'system_ids'), ('Brands', 'brand_scope', 'brand_ids'), ('Products', 'product_scope', 'product_ids')]),
            'Stock search domain applied: ' + ('Yes' if self.use_stock_filters and self.source_domain else 'No'),
            'Reserved Qty = total stock.quant reserved_quantity in selected company internal locations, including non-sales reservations.',
            'Available Qty = On Hand Qty - Reserved Qty. Faulty stock remains included in On Hand Qty.',
            'Average Unit Cost (Landed) = historical received PO value plus validated landed charges, divided by historical received quantity.',
            'Gross completed supplier receipts; returns are not netted. Unreceived POs and unallocated freight/duties are excluded. No receipt history: cost blank.',
            'Faulty locations: ' + (', '.join(self.faulty_location_ids.mapped('complete_name')) or 'None selected; faulty quantities shown as zero.'),
            'Department, System and Brand use product classification fields; missing mappings are blank.'
        ]):
            info.write(row, 0, message)
        book.close()
        self.write({'file_data': base64.b64encode(output.getvalue()), 'file_name': 'Inventory_Report.xlsx'})
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form', 'target': 'new', 'name': _('Inventory Report')}
