from datetime import timedelta
import base64
import io
import xlsxwriter
from odoo import fields, models, _
from odoo.exceptions import UserError

class ValuationWizard(models.TransientModel):
    _name = 'dvz.stock.valuation.wizard'
    _description = 'Purchase Price and Stock Valuation Analysis'
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    date_from = fields.Date()
    date_to = fields.Date(default=fields.Date.context_today, required=True)
    product_ids = fields.Many2many('product.product')
    department_id = fields.Many2one('dvz.product.department')
    system_id = fields.Many2one('dvz.product.system')
    brand_id = fields.Many2one('dvz.product.brand')
    supplier_id = fields.Many2one('res.partner')
    file_data = fields.Binary(readonly=True)
    file_name = fields.Char(readonly=True)

    def action_export(self):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_manager') or not self.env.user.has_group('purchase.group_purchase_user'):
            raise UserError(_('Inventory manager and Purchase access are required.'))
        if self.company_id not in self.env.companies:
            raise UserError(_('Company is not allowed.'))
        if self.date_from and self.date_from > self.date_to:
            raise UserError(_('Invalid date range.'))
        Move = self.env['stock.move'].with_company(self.company_id)
        dom = [('company_id','=',self.company_id.id),('state','=','done'),('purchase_line_id','!=',False),('location_id.usage','=','supplier'),('date','<',fields.Datetime.to_datetime(self.date_to) + timedelta(days=1))]
        if self.date_from: dom.append(('date','>=',fields.Datetime.to_datetime(self.date_from)))
        if self.product_ids: dom.append(('product_id','in',self.product_ids.ids))
        for field, rec in [('dvz_product_department_id',self.department_id),('dvz_product_system_id',self.system_id),('dvz_product_brand_id',self.brand_id)]:
            if rec: dom.append(('product_id.product_tmpl_id.'+field,'=',rec.id))
        if self.supplier_id: dom.append(('purchase_line_id.order_id.partner_id','=',self.supplier_id.id))
        moves = Move.search(dom, order='date,id')
        output = io.BytesIO()
        wb = xlsxwriter.Workbook(output, {'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False})
        header = wb.add_format({'bold':True,'bg_color':'#17365D','font_color':'white'})
        num = wb.add_format({'num_format':'#,##0.00'})
        currency = self.company_id.currency_id
        ws = wb.add_worksheet('PO Receipt Prices')
        headers = ['Receipt date UTC','Receipt','PO','Supplier','Internal reference','Product','Department','System','Brand','Received qty (stock UoM)','Stock UoM','PO unit price','PO UoM','PO currency','Gross PO unit price in company currency / stock UoM','Discounted PO receipt amount (company currency)','Native remaining qty (current)','Native remaining value (current)','Remaining at discounted PO price (analytical)']
        ws.write_row(0,0,headers,header)
        totals = {}
        for i,m in enumerate(moves,1):
            p=m.product_id; t=p.product_tmpl_id; line=m.purchase_line_id; po=line.order_id
            pu=line.product_uom_id
            qty=m.product_uom._compute_quantity(m.quantity,p.uom_id,round=False)
            price=pu._compute_price(line.price_unit,p.uom_id)
            price=po.currency_id._convert(price,currency,self.company_id,m.date.date(),round=False)
            net=price*(1-(line.discount if 'discount' in line._fields else 0)/100)
            rem=m.remaining_qty if 'remaining_qty' in m._fields else None
            rv=m.remaining_value if 'remaining_value' in m._fields else None
            vals=[str(m.date),m.picking_id.name or m.reference or '',po.name,po.partner_id.display_name,p.default_code or '',p.display_name,t.dvz_product_department_id.name or '',t.dvz_product_system_id.name or '',t.dvz_product_brand_id.name or '',qty,p.uom_id.name,line.price_unit,pu.name,po.currency_id.name,price,qty*net,rem,rv,rem*net if rem is not None else None]
            ws.write_row(i,0,vals)
            a=totals.setdefault(p.id,[p,0,0]); a[1]+=qty; a[2]+=qty*net
        ws.freeze_panes(1,0); ws.autofilter(0,0,len(moves),len(headers)-1); ws.set_column(0,18,22); ws.set_column(5,5,38)
        avg=wb.add_worksheet('Weighted Purchase Cost')
        avg.write_row(0,0,['Reference','Product','UoM','Received quantity','Net PO receipt amount','Weighted purchase price','Current Odoo unit cost','Company currency'],header)
        for i,(p,q,v) in enumerate(totals.values(),1):
            avg.write_row(i,0,[p.default_code or '',p.display_name,p.uom_id.name,q,v,v/q if q else None,p.standard_price,currency.name])
        avg.set_column(0,7,24); avg.freeze_panes(1,0); avg.autofilter(0,0,len(totals),7)
        notes=wb.add_worksheet('Method and limitations')
        for i,s in enumerate(['Company: '+self.company_id.display_name,'Currency: '+currency.name,'Receipt date filters use UTC.','PO prices are current PO line prices, converted at receipt date; discounts applied separately; taxes and landed costs excluded from analytical price.','Weighted purchase cost is gross incoming receipt quantity weighted net PO price, not Odoo AVCO; returns are not netted.','Native remaining quantities and values are current, not historical; blank if fields unavailable.','Receipt price analysis is not accounting valuation; use native Stock and Moves Analysis reports for official figures.','Only direct completed supplier receipts linked to PO lines are included.']): notes.write(i,0,s)
        notes.set_column(0,0,125)
        wb.close()
        self.write({'file_data':base64.b64encode(output.getvalue()),'file_name':'stock_purchase_valuation.xlsx'})
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'view_mode':'form','target':'new'}
