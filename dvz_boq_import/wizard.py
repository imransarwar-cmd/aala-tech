from odoo import fields, models, Command
from odoo.exceptions import UserError
from .parser import rows, text, HEADERS
import base64
from io import BytesIO
import xlsxwriter

def header(b):
    return [b.name,b.sale_id.name,b.analytic_id.code or b.analytic_id.name or '',b.partner_id.name,
            ', '.join(sorted(b.department_ids.mapped('name'))),
            ', '.join(sorted(b.system_ids.mapped('name'))),', '.join(sorted(b.brand_ids.mapped('name'))),b.area or '']

class Upload(models.TransientModel):
    _name='dvz.boq.import'
    _description='BOQ spreadsheet import'
    boq_id=fields.Many2one('dvz.boq',required=True)
    file=fields.Binary(string='Excel workbook',required=True,attachment=False)
    filename=fields.Char()
    replace=fields.Boolean(string='Replace unlinked product rows only')

    def action_load(self):
        self.ensure_one()
        self.check_access('read')
        b=self.boq_id
        b._edit()
        try:
            items=rows(base64.b64decode(self.file))
        except Exception as exc:
            raise UserError('Cannot load workbook. '+str(exc)) from exc
        pending=b.line_ids.filtered(lambda l:not l.display_type and not l.is_linked)
        cmds=[Command.delete(line.id) for line in pending] if self.replace else []
        start=max(b.line_ids.mapped('sequence') or [0])
        products={}
        partners={}
        for n,v,qty in items:
            if v[8] not in products:
                products[v[8]]=self.env['product.product'].search([
                    ('default_code','=',v[8]),('company_id','in',[False,b.company_id.id])],limit=2)
            if v[11] not in partners:
                partners[v[11]]=self.env['res.partner'].search([
                    ('name','=',v[11]),('company_id','in',[False,b.company_id.id])],limit=2)
            product,vendor=products[v[8]],partners[v[11]]
            if len(product)!=1 or len(vendor)!=1:
                raise UserError(f'Row {n}: part {v[8]} and supplier {v[11]} must each match one active record exactly.')
            expected=header(b)
            for i,val in enumerate(expected):
                if v[i] and v[i].casefold()!=text(val).casefold():
                    raise UserError(f'Row {n}: {HEADERS[i]} differs from Odoo. Check the record or leave this cell blank.')
            desc=v[9] if v[9].strip('- ') else product.name
            cmds.append(Command.create(dict(sequence=start+n,product_id=product.id,vendor_id=vendor.id,qty=qty,description=desc)))
        b.write({'line_ids':cmds})
        b.message_post(body=f'Presales uploaded {len(items)} BOQ items.')
        return {'type':'ir.actions.act_window_close'}

class Boq(models.Model):
    _inherit='dvz.boq'

    def action_template(self):
        self.ensure_one()
        self.check_access('read')
        buf=BytesIO()
        with xlsxwriter.Workbook(buf,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False}) as book:
            sheet=book.add_worksheet('BOQ')
            sheet.hide_gridlines(2)
            sheet.freeze_panes(2,3)
            title=book.add_format({'bold':True,'font_size':14,'bg_color':'#17334D','font_color':'white','valign':'vcenter'})
            sheet.merge_range('B1:N1',self.name+'   |   Project BOQ   •   '+self.project,title)
            sheet.set_row(0,32)
            sheet.set_row(1,42)
            fmt=book.add_format({'bold':True,'text_wrap':True,'valign':'vcenter','font_color':'white','bg_color':'#14736A'})
            sheet.write_row(1,1,HEADERS,fmt)
            sheet.set_column(0,0,3)
            blue=book.add_format({'font_color':'#1458AE','num_format':'@'})
            for i,width in enumerate([15,16,22,32,22,21,20,18,24,45,12,32,35],1):
                sheet.set_column(i,i,width,blue if i in (9,10,12) else None)
            sheet.data_validation('L3:L2002',{'validate':'decimal','criteria':'>','value':0})
            sheet.write_row(2,1,header(self))
            for index,l in enumerate(self.line_ids.filtered(lambda l:not l.display_type and not l.is_linked),2):
                vals=header(self)
                if index>2:
                    vals[4:7]=['','','']
                sheet.write_row(index,1,vals+[l.product_id.default_code or '',l.description,l.qty,l.vendor_id.name or '',l.remarks])
            sheet.write_comment('F2','F to H show the BOQ header once. Update these selections in Odoo before downloading.')
            sheet.write_comment('J2','Enter the exact Odoo internal reference. Keep leading zeroes.')
            sheet.write_comment('M2','One existing supplier name per row. Use the exact Odoo spelling.')
            sheet.write_comment('N2','Odoo controls this status. Imported remarks are ignored.')
        a=self.env['ir.attachment'].create({'name':self.name+'.xlsx','type':'binary','datas':base64.b64encode(buf.getvalue()),
            'res_model':self._name,'res_id':self.id,'mimetype':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})
        return {'type':'ir.actions.act_url','url':f'/web/content/{a.id}?download=true','target':'self'}
