import base64
import io
import xlsxwriter
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .extension import _header_account

class CostSummary(models.TransientModel):
    _name = 'dvz.delivery.cost.summary'
    _description = 'Analytic Project Cost Summary'
    name = fields.Char(compute='_compute_name')
    sale_order_id = fields.Many2one('sale.order', readonly=True)
    order_ids = fields.Many2many('sale.order', readonly=True)
    invoice_ids = fields.Many2many('account.move', readonly=True)
    invoiced = fields.Monetary(readonly=True)
    outstanding = fields.Monetary(readonly=True)
    export_file = fields.Binary(readonly=True, attachment=False)
    export_name = fields.Char(readonly=True)

    @api.depends('account_id.name', 'sale_order_id.name')
    def _compute_name(self):
        for rec in self:
            rec.name = 'Project Costing - ' + ' / '.join(filter(None, [rec.sale_order_id.name, rec.account_id.display_name])) if rec.account_id else 'Project Costing'

    def _open_records(self, records, title):
        self.ensure_one()
        return {'type':'ir.actions.act_window','name':title,'res_model':records._name,'view_mode':'list,form','domain':[('id','in',records.ids)],'target':'current'}

    def action_orders(self):
        return self._open_records(self.order_ids, 'Sales Orders')

    def action_invoices(self):
        return self._open_records(self.invoice_ids, 'Customer Invoices')

    def action_purchases(self):
        return self._open_records(self.line_ids.mapped('purchase_id'), 'Purchase Orders')

    def action_bills(self):
        return self._open_records(self.line_ids.mapped('move_id').filtered(lambda m:m.move_type in ('in_invoice','in_refund')), 'Vendor Bills')

    def action_export(self):
        self.ensure_one()
        self.action_refresh()
        stream=io.BytesIO()
        book=xlsxwriter.Workbook(stream, {'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False})
        head=book.add_format({'bold':True,'bg_color':'#17365D','font_color':'white'})
        money=book.add_format({'num_format':'#,##0.00;[Red](#,##0.00)'})
        sheet=book.add_worksheet('Summary'); sheet.set_column(0,0,35); sheet.set_column(1,1,60)
        sheet.write_row(0,0,['Project Costing',self.name],head)
        for i,(label,val) in enumerate([('Currency',self.currency_id.name),('Contract value',self.project_value),('Direct cost',self.direct_cost),('Indirect cost',self.indirect_cost),('Total cost',self.total_cost),('Contract value less cost',self.profit),('Margin %',self.margin),('Posted invoices excl VAT',self.invoiced),('Outstanding incl VAT',self.outstanding),('Scope',self.note)],1):
            sheet.write(i,0,label); sheet.write(i,1,val,money if isinstance(val,(int,float)) else None)
        detail=book.add_worksheet('Cost Details'); detail.freeze_panes(1,0); detail.set_column(0,16,19); detail.set_column(2,2,55); detail.set_column(5,5,22); detail.set_column(6,6,55)
        detail.write_row(0,0,['Date','Category','Description','Supplier','Product','Product Code','Product Description','SO Delivered Qty','PO Ordered Qty','PO Received Qty','UoM','Allocated unit cost','PO','Cost Source','Bill / Journal','Payment status','Allocated cost'],head)
        for i,l in enumerate(self.line_ids,1):
            detail.write_row(i,0,[str(l.date or ''),l.category or '',l.description or '',l.partner_id.display_name or '',l.product_id.display_name or '',l.dvz_product_code or '',l.dvz_product_description or '',l.so_delivered_qty,l.po_ordered_qty,l.po_received_qty,l.uom_id.name or '',l.unit_cost,l.purchase_id.name or '',dict(l._fields['cost_source'].selection).get(l.cost_source,'') or '',l.move_id.name or '',l.payment_status or '',l.amount])
        detail.autofilter(0,0,len(self.line_ids),16)
        inv=book.add_worksheet('Customer Invoices'); inv.set_column(0,4,24); inv.write_row(0,0,['Invoice','Date','Currency','Untaxed','Residual'],head)
        for i,m in enumerate(self.invoice_ids,1): inv.write_row(i,0,[m.name,str(m.invoice_date or ''),m.currency_id.name,m.amount_untaxed,m.amount_residual])
        book.close()
        self.write({'export_file':base64.b64encode(stream.getvalue()),'export_name':'Project_Costing.xlsx'})
        return {'type':'ir.actions.act_url','url':'/web/content?model=%s&id=%s&field=export_file&filename_field=export_name&download=true'%(self._name,self.id),'target':'self'}

    company_id = fields.Many2one('res.company', required=True, default=lambda s:s.env.company)
    account_id = fields.Many2one('account.analytic.account', required=True, string='Analytic Account')
    currency_id = fields.Many2one(related='company_id.currency_id')
    project_value = fields.Monetary(readonly=True)
    direct_cost = fields.Monetary(readonly=True)
    indirect_cost = fields.Monetary(readonly=True)
    total_cost = fields.Monetary(readonly=True)
    profit = fields.Monetary(readonly=True)
    margin = fields.Float(readonly=True)
    line_ids = fields.One2many('dvz.delivery.cost.summary.line','wizard_id',readonly=True)
    note = fields.Text(readonly=True)
    so_products_only = fields.Boolean(
        string='SO Products Only',
        default=False,
        help='When a Sales Order is selected, show accounting cost lines only for products present on its order lines. It does not change or delete journal entries.',
    )

    def action_refresh(self):
        self.ensure_one()
        if self.company_id not in self.env.companies or (self.account_id.company_id and self.account_id.company_id != self.company_id):
            raise UserError(_('Select an analytic account in an allowed company.'))
        orders = self.env['sale.order'].search([('company_id','=',self.company_id.id),('state','=','sale')]).filtered(lambda o:_header_account(o)==self.account_id)
        invoices=orders.mapped('invoice_ids').filtered(lambda m:m.state=='posted' and m.move_type in ('out_invoice','out_refund'))
        invoiced=sum(m.currency_id._convert(m.amount_untaxed*(-1 if m.move_type=='out_refund' else 1),self.currency_id,self.company_id,m.invoice_date or m.date) for m in invoices)
        outstanding=sum(m.currency_id._convert(m.amount_residual*(-1 if m.move_type=='out_refund' else 1),self.currency_id,self.company_id,m.invoice_date or m.date) for m in invoices)
        value = sum(o.currency_id._convert(o.amount_untaxed,self.currency_id,self.company_id,fields.Date.to_date(o.date_order)) for o in orders)
        lines = self.env['account.analytic.line'].search([('account_id','=',self.account_id.id),('company_id','=',self.company_id.id)])
        rows=[]; direct=indirect=0; skipped=0; excluded_so_products=0
        so_product_ids = set()
        if self.sale_order_id:
            so_product_ids = set(self.sale_order_id.order_line.filtered(
                lambda ln: ln.product_id and not ln.display_type and not ln.is_downpayment
            ).mapped('product_id').ids)
        for line in lines:
            ml = line.move_line_id if 'move_line_id' in line._fields else False
            if not ml or ml.move_id.state != 'posted' or ml.account_id.account_type not in ('expense','expense_direct_cost','expense_depreciation'):
                skipped+=1
                continue
            # Product filtering changes only the preview; posted accounting amounts stay untouched.
            if self.so_products_only and self.sale_order_id and ml.product_id.id not in so_product_ids:
                excluded_so_products += 1
                continue
            move=ml.move_id
            po_line = ml.purchase_line_id if 'purchase_line_id' in ml._fields else False
            # Never use a PO for a different product merely because it is linked to a bill.
            po_line = po_line if po_line and po_line.product_id == ml.product_id else False
            purchase=po_line.order_id if po_line else False
            is_direct=bool(purchase) or ml.account_id.account_type=='expense_direct_cost'
            amount=-line.amount
            if is_direct: direct+=amount
            else: indirect+=amount
            qty=line.unit_amount
            rows.append(fields.Command.create(dict(date=line.date,description=line.name,category='direct' if is_direct else 'indirect',partner_id=move.partner_id.id, purchase_id=purchase.id if purchase else False, move_id=move.id, analytic_line_id=line.id, amount=amount,quantity=qty,unit_cost=amount/qty if qty else 0,product_id=ml.product_id.id,uom_id=line.product_uom_id.id if 'product_uom_id' in line._fields else False,payment_status=move.payment_state if move.move_type in ('in_invoice','in_refund') else '', po_line_id=po_line.id if po_line else False)))
        self.write(dict(order_ids=[fields.Command.set(orders.ids)],invoice_ids=[fields.Command.set(invoices.ids)],invoiced=invoiced,outstanding=outstanding,line_ids=[fields.Command.clear()]+rows,project_value=value,direct_cost=direct,indirect_cost=indirect,total_cost=direct+indirect,profit=value-direct-indirect,margin=(value-direct-indirect)/value*100 if value else 0,note=_('Posted expense-account analytic allocations only. %s other analytic entries excluded. PO commitments, unallocated inventory valuation and non-accounting timesheets are not included. Project value is confirmed SO value, not recognized revenue.')%skipped + (_(' %s other-product accounting lines excluded by SO Products Only.') % excluded_so_products if self.so_products_only and self.sale_order_id else '')))
        return {'type':'ir.actions.act_window','name':self.name,'res_model':self._name,'res_id':self.id,'view_mode':'form','target':'current'}

class CostSummaryLine(models.TransientModel):
    _name='dvz.delivery.cost.summary.line'
    _description='Analytic Cost Detail'
    wizard_id=fields.Many2one('dvz.delivery.cost.summary',required=True,ondelete='cascade')
    currency_id=fields.Many2one(related='wizard_id.currency_id')
    date=fields.Date()
    description=fields.Char()
    category=fields.Selection([('direct','Direct Cost'),('indirect','Indirect Cost')])
    partner_id=fields.Many2one('res.partner')
    purchase_id=fields.Many2one('purchase.order')
    po_line_id = fields.Many2one('purchase.order.line', readonly=True, string='Matched PO Line',
        help='Exact Purchase Order line linked to this posted bill line, with the same product.')
    po_ordered_qty = fields.Float(string='PO Ordered Qty', compute='_compute_po_quantity', readonly=True,
        digits='Product Unit of Measure', help='Original quantity from the matched PO line; this may repeat on multiple bill/analytic rows and must not be summed.')
    po_received_qty = fields.Float(string='PO Received Qty', compute='_compute_po_quantity', readonly=True,
        digits='Product Unit of Measure', help='Quantity received against the matched PO line; not the Sales Order delivered quantity.')
    cost_source = fields.Selection([('po','PO-linked Bill'), ('analytic','Analytic / Other')],
        string='Cost Source', compute='_compute_po_quantity', readonly=True)

    @api.depends('po_line_id', 'po_line_id.product_qty', 'po_line_id.qty_received')
    def _compute_po_quantity(self):
        for line in self:
            po_line = line.po_line_id
            line.po_ordered_qty = po_line.product_qty if po_line else 0.0
            line.po_received_qty = po_line.qty_received if po_line else 0.0
            line.cost_source = 'po' if po_line else 'analytic'
    move_id=fields.Many2one('account.move')
    analytic_line_id=fields.Many2one('account.analytic.line')
    amount=fields.Monetary()
    payment_status=fields.Char()
    quantity=fields.Float(string='Analytic Quantity')
    so_delivered_qty=fields.Float(string='SO Delivered Qty', compute='_compute_so_delivered_qty', digits='Product Unit of Measure', readonly=True,
        help='Total delivered quantity on the linked Sales Order for this product. This is not the analytic line quantity. When multiple accounting rows share a product, this SO total repeats and must not be summed across the accounting rows.')
    unit_cost=fields.Monetary()
    product_id=fields.Many2one('product.product')
    dvz_product_code=fields.Char(string='Product Code', related='product_id.default_code', readonly=True)
    dvz_product_description=fields.Char(string='Product Description', compute='_compute_dvz_product_description', readonly=True)
    uom_id=fields.Many2one('uom.uom')

    @api.depends('product_id', 'product_id.name')
    def _compute_dvz_product_description(self):
        for line in self:
            line.dvz_product_description = line.product_id.name or False

    @api.depends('wizard_id.sale_order_id', 'product_id')
    def _compute_so_delivered_qty(self):
        for line in self:
            order = line.wizard_id.sale_order_id
            if not order or not line.product_id:
                line.so_delivered_qty = 0.0
                continue
            relevant_lines = order.order_line.filtered(
                lambda so_line: so_line.product_id == line.product_id
                and not so_line.display_type
                and not so_line.is_downpayment
            )
            line.so_delivered_qty = sum(relevant_lines.mapped('qty_delivered'))

    def _dvz_so_completed_delivery_moves(self):
        """Only posted customer-delivery moves for this SO and this product.

        PO receipts, internal transfers and other Sales Orders are excluded.
        """
        self.ensure_one()
        order = self.wizard_id.sale_order_id
        if not order or not self.product_id:
            return self.env['stock.move']
        sale_lines = order.order_line.filtered(
            lambda sol: sol.product_id == self.product_id
            and not sol.display_type and not sol.is_downpayment
        )
        if not sale_lines:
            return self.env['stock.move']
        return self.env['stock.move'].search([
            ('sale_line_id', 'in', sale_lines.ids),
            ('product_id', '=', self.product_id.id),
            ('company_id', '=', order.company_id.id),
            ('state', '=', 'done'),
            ('picking_id', '!=', False),
            ('location_dest_id.usage', '=', 'customer'),
        ])

    has_so_delivery_moves = fields.Boolean(
        string='Has Delivery Lines',
        compute='_compute_has_so_delivery_moves',
    )

    @api.depends('wizard_id.sale_order_id', 'product_id')
    def _compute_has_so_delivery_moves(self):
        for line in self:
            line.has_so_delivery_moves = bool(line._dvz_so_completed_delivery_moves())

    def action_open_so_delivered_moves(self):
        self.ensure_one()
        moves = self._dvz_so_completed_delivery_moves()
        if not moves:
            raise UserError(_(
                'No completed customer-delivery stock moves were found for this '
                'product on the selected Sales Order.'
            ))
        return {
            'type': 'ir.actions.act_window',
            'name': _('SO Delivered Lines: %s') % self.product_id.display_name,
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', moves.ids)],
            'context': {'create': False, 'edit': False, 'delete': False},
            'target': 'current',
        }

    def action_open_purchase(self):
        self.ensure_one()
        return self._open_source(self.purchase_id)

    def action_open_bill(self):
        self.ensure_one()
        return self._open_source(self.move_id)

    def _open_source(self, record):
        if not record: raise UserError(_('No linked document.'))
        return {'type':'ir.actions.act_window','name':record.display_name,'res_model':record._name,'res_id':record.id,'view_mode':'form','target':'current'}

class SaleOrder(models.Model):
    _inherit='sale.order'
    def action_dvz_actual_cost_summary(self):
        self.ensure_one()
        account=_header_account(self)
        if not account: raise UserError(_('Select an Analytic Account under Other Info first.'))
        wizard=self.env['dvz.delivery.cost.summary'].create({'account_id':account.id,'company_id':self.company_id.id,'sale_order_id':self.id,'so_products_only':True})
        return wizard.action_refresh()
