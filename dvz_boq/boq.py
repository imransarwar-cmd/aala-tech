from math import isfinite
from odoo.tools.float_utils import float_round
from odoo import api, fields, models, Command
from odoo.exceptions import UserError, AccessError

_BUILD=object()

class Boq(models.Model):
    _name='dvz.boq'
    _description='Project bill of quantities'
    _order='id desc'
    _inherit=['mail.thread']
    _check_company_auto=True

    name=fields.Char(default='New',readonly=True,copy=False,required=True,index=True)
    company_id=fields.Many2one('res.company',default=lambda s:s.env.company,required=True,readonly=True)
    partner_id=fields.Many2one('res.partner',string='Customer',required=True,check_company=True,ondelete='restrict')
    project=fields.Char(required=True,tracking=True)
    analytic_id=fields.Many2one('account.analytic.account',string='Analytical code',check_company=True,ondelete='restrict',tracking=True)
    area=fields.Char(tracking=True)
    sale_id=fields.Many2one('sale.order',readonly=True,copy=False,check_company=True,ondelete='restrict',index=True)
    line_ids=fields.One2many('dvz.boq.line','boq_id',copy=False)
    purchase_ids=fields.One2many('purchase.order','dvz_boq_id',readonly=True,copy=False)
    state=fields.Selection([('draft','New items'),('sales','SO prepared'),('ready','Orders prepared'),('locked','Order confirmed')],default='draft',readonly=True,copy=False,tracking=True)
    auto_email=fields.Boolean(string='Queue supplier email on PO confirmation',copy=False,tracking=True)
    cc_ids=fields.Many2many('res.users',string='Internal CC',domain=[('share','=',False)],tracking=True)
    _number=models.Constraint('unique(name)','Duplicate BOQ number.')
    _order_link=models.Constraint('unique(sale_id)','Sales order already linked.')

    department_ids=fields.Many2many('division.master','dvz_boq_department_rel','boq_id','department_id',string='Department',tracking=True)
    system_ids=fields.Many2many('system.master','dvz_boq_system_rel','boq_id','system_id',string='System',tracking=True)
    brand_ids=fields.Many2many('dvz.brand','dvz_boq_brand_rel','boq_id','brand_id',string='Brand',tracking=True)
    # Historical header kept for review only. Never treat product.brand IDs as dvz.brand IDs.
    brand_id=fields.Many2one('product.brand',string='Legacy product brand',readonly=True,copy=False,ondelete='restrict')
    sale_count=fields.Integer(compute='_count_sales')
    purchase_count=fields.Integer(compute='_count_purchases',groups='dvz_boq.manager')

    previous_sale_ids=fields.Many2many('sale.order','dvz_boq_previous_sales','boq_id','sale_id',readonly=True,copy=False,check_company=True)
    warehouse_id=fields.Many2one(related='sale_id.warehouse_id',string='Stock warehouse')
    sales_engineer_id=fields.Many2one('hr.employee',tracking=True,check_company=True)
    reference=fields.Char(string='Tracking reference',tracking=True)
    notes=fields.Text(string='Internal notes',tracking=True)
    @api.depends('sale_id','previous_sale_ids')
    def _count_sales(self):
        for b in self:
            b.sale_count=len(b.sale_id | b.previous_sale_ids)

    @api.depends('purchase_ids.state')
    def _count_purchases(self):
        for b in self:
            b.purchase_count=len(b._orders())

    def action_open_sale(self):
        self.ensure_one()
        self.check_access('read')
        if not self.sale_id:
            raise UserError('Save the BOQ first.')
        orders=self.sale_id | self.previous_sale_ids
        orders.check_access('read')
        if len(orders)>1:
            return dict(type='ir.actions.act_window',name='Sales Orders',res_model='sale.order',
                        views=[(False,'list'),(False,'form')],domain=[('id','in',orders.ids)],context={'create':False})
        return dict(type='ir.actions.act_window',name='Sales Order',res_model='sale.order',
                    views=[(False,'form')],res_id=self.sale_id.id,context={'create':False})

    def action_open_purchases(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('dvz_boq.manager'):
            raise AccessError('BOQ Manager required.')
        orders=self._orders()
        orders.check_access('read')
        action=dict(type='ir.actions.act_window',name='Purchase Orders · '+self.name,
                    res_model='purchase.order',domain=[('id','in',orders.ids)],
                    views=[(False,'list'),(False,'form')],context={'create':False})
        if len(orders)==1:
            action.update(views=[(False,'form')],res_id=orders.id)
        return action

    @api.onchange('department_ids')
    def _filter_systems(self):
        self.system_ids=self.system_ids.filtered(lambda sys:sys.division in self.department_ids)

    @api.constrains('department_ids','system_ids')
    def _validate_systems(self):
        for b in self:
            if any(sys.division not in b.department_ids for sys in b.system_ids):
                raise UserError('Each system must belong to a selected department.')

    def _sales_header(self,changed=()):
        self.ensure_one()
        values={}
        if self.area or 'area' in changed:
            values['dvz_area']=self.area
        if self.sales_engineer_id or 'sales_engineer_id' in changed:
            values['dvz_sales_engineer_id']=self.sales_engineer_id.id
        if self.department_ids or self.system_ids or {'department_ids','system_ids'}.intersection(changed):
            values.update(dvz_department_ids=[Command.set(self.department_ids.ids)],
                          dvz_system_ids=[Command.set(self.system_ids.ids)])
        if 'brand_ids' in changed or (self.brand_ids and not changed):
            values['brand_ids']=[Command.set(self.brand_ids.ids)]
        return values

    @api.model_create_multi
    def create(self, vals_list):
        for v in vals_list:
            v.update(company_id=self.env.company.id,name=self.env['ir.sequence'].next_by_code('dvz.boq'),
                     sale_id=False,previous_sale_ids=[],state='draft',purchase_ids=[],auto_email=False,cc_ids=[])
        records=super().create(vals_list)
        for b in records:
            values=dict(partner_id=b.partner_id.id,company_id=b.company_id.id,origin=b.name,order_line=[])
            values.update(b._sales_header())
            so=self.env['sale.order'].with_context({},allowed_company_ids=[b.company_id.id]).create(values)
            if so.state!='draft' or so.order_line:
                raise UserError('The new quotation must be empty and in draft.')
            super(Boq,b).write({'sale_id':so.id})
        return records

    def _lock(self):
        for b in self.sorted('id'):
            self.env.cr.execute('SELECT id FROM dvz_boq WHERE id=%s FOR UPDATE',[b.id])
        self.invalidate_recordset(['state','line_ids','purchase_ids','sale_id','previous_sale_ids'])

    def _edit(self):
        self.check_access('write')
        self._lock()


    def _manager(self):
        if not self.env.user.has_group('dvz_boq.manager'):
            raise AccessError('BOQ Manager required.')
        self.check_access('write')

    def write(self, vals):
        if {'partner_id','company_id','name','state','sale_id','purchase_ids','previous_sale_ids'} & vals.keys():
            raise UserError('Customer and document links are fixed after registration.')
        if {'auto_email','cc_ids'} & vals.keys():
            self._manager()
        changed={'department_ids','system_ids','brand_ids','area','sales_engineer_id'} & vals.keys()
        if changed or {'project','area','analytic_id','line_ids','cc_ids','auto_email'} & vals.keys():
            self._edit()
        if 'analytic_id' in vals:
            for b in self:
                if b.analytic_id.id!=vals['analytic_id'] and any(b.line_ids.mapped('is_linked')):
                    raise UserError('Existing lines have an analytic allocation. Use a separate BOQ for another account.')
        result=super().write(vals)
        if changed:
            for b in self:
                if b.sale_id.state!='draft':
                    b.message_post(body='Header saved for future drafts. Existing sent or confirmed orders were preserved.')
                    continue
                b.sale_id.write(b._sales_header(changed))
        return result

    def _state(self, value):
        super(Boq,self).write({'state':value})

    def _orders(self):
        return self.purchase_ids.filtered(lambda p:p.state!='cancel')

    def _prepare_check(self):
        self.ensure_one()
        self._manager()
        self._lock()
        if self.company_id!=self.env.company or not self.analytic_id:
            raise UserError('Select the BOQ company and project analytic account.')
        if self.company_id.boq_require_class and not (self.department_ids and self.system_ids and self.brand_ids):
            raise UserError('Complete Department, System and Brand first.')
        if not self.sale_id or self.sale_id.partner_id!=self.partner_id:
            raise UserError('Check the current quotation and customer.')
        if self.sale_id.state=='cancel':
            raise UserError('Review the cancelled sales order before continuing.')

    def action_reopen(self):
        # Compatibility for a cached 1.0/1.1 form. Never restore the old delete/reset path.
        raise UserError('This BOQ form is outdated. Upgrade dvz_boq and refresh the page. Add new rows directly. No lines were removed.')

    def action_prepare(self):
        self._prepare_check()
        lines=self.line_ids.filtered(lambda l:not l.sale_rows)
        if not lines or (not lines.filtered(lambda l:not l.display_type) and (not self.sale_id.order_line or self.sale_id.state!='draft')):
            raise UserError('No new product lines to send to Sales.')
        lines._valid()
        so=self.sale_id
        if so.state!='draft':
            if not self.company_id.boq_supplement:
                raise UserError('The quotation is already sent or confirmed. Enable supplementary quotations or use a new BOQ.')
            new=self.env['sale.order'].with_context({},allowed_company_ids=[self.company_id.id]).create(dict(
                self._sales_header(),partner_id=self.partner_id.id,company_id=self.company_id.id,
                origin=self.name,warehouse_id=so.warehouse_id.id,currency_id=so.currency_id.id,
                pricelist_id=so.pricelist_id.id))
            super(Boq,self).write({'previous_sale_ids':[Command.link(so.id)],'sale_id':new.id})
            so=new
        if so.state!='draft' or so.locked:
            raise UserError('Choose an editable quotation. Existing Sales locks are respected.')
        seq=max(so.order_line.mapped('sequence') or [0])
        values=self._sales_header()
        values['order_line']=[Command.create(dict(l._values(True),sequence=seq+i)) for i,l in enumerate(lines,1)]
        if 'analytic_account_id' in so._fields and so._fields['analytic_account_id'].comodel_name=='account.analytic.account':
            if so.analytic_account_id and so.analytic_account_id!=self.analytic_id:
                raise UserError('The quotation has a different analytic account.')
            values['analytic_account_id']=self.analytic_id.id
        so.with_context(dvz_boq_build=_BUILD).write(values)
        if any(len(l.sale_rows)!=1 for l in lines):
            raise UserError('Sales line link check failed.')
        self._state('sales')
        self.message_post(body=f'{so.name} · {len(lines)} rows appended. Existing lines preserved.')

    def action_prepare_purchase(self):
        self._prepare_check()
        lines=self.line_ids.filtered(lambda l:not l.display_type and not l.purchase_rows and not l.stock_done)
        if not lines:
            raise UserError('No outstanding items. Existing orders have been kept.')
        if any(not l.sale_rows or l.sale_rows.order_id.state=='cancel' for l in lines):
            raise UserError('Prepare the new sales items first and check cancelled orders.')
        if not self.warehouse_id:
            raise UserError('Choose the warehouse on the sales quotation first.')
        lines._valid()
        vendors={}
        for line in lines:
            if line.cover_qty:
                if not self.company_id.boq_allow_cover or not line.cover_source or not line.cover_ref or not line.cover_ref.strip():
                    raise UserError('Select free or reserved stock, enter its reference and check company permission.')
            if line.buy_qty:
                if not line.vendor_id or not line.product_id.purchase_ok:
                    raise UserError('Select a supplier and a purchasable product for each item to buy.')
                vendors.setdefault(line.vendor_id,[]).append(line)
        for product in lines.product_id:
            rows=lines.filtered(lambda r:r.product_id==product)
            if sum(rows.mapped('cover_qty'))>max(0,rows[0].on_hand)+1e-8:
                raise UserError('Stock coverage exceeds on-hand quantity for '+product.display_name)
            for source,available in [('free',rows[0].spare),('reserved',rows[0].reserved)]:
                used=sum(r.cover_qty for r in rows if r.cover_source==source)
                if used>max(0,available)+1e-8:
                    raise UserError('Not enough '+source+' stock for '+product.display_name)
        created=[]
        for vendor,items in vendors.items():
            drafts=self.env['purchase.order'].browse()
            if self.company_id.boq_reuse_rfqs:
                drafts=self._orders().filtered(lambda p:p.state=='draft' and p.partner_id==vendor
                    and p.picking_type_id==self.warehouse_id.in_type_id and not p.sudo().dvz_mail_id)
                if len(drafts)>1:
                    raise UserError('Multiple matching drafts. Disable RFQ reuse to prepare a separate batch.')
            seq=max(drafts.order_line.mapped('sequence') or [0]) if drafts else 0
            commands=[Command.create(dict(l._values(False),sequence=i)) for i,l in enumerate(items,seq+1)]
            if drafts:
                po=drafts
                po.with_context(dvz_boq_build=_BUILD).write({'order_line':commands})
            else:
                po=self.env['purchase.order'].with_context({},allowed_company_ids=[self.company_id.id],dvz_boq_build=_BUILD).create({
                    'partner_id':vendor.id,'company_id':self.company_id.id,'origin':self.name,
                    'dvz_boq_id':self.id,'picking_type_id':self.warehouse_id.in_type_id.id,'order_line':commands})
            created.append(po.name)
            if any(len(l.purchase_rows)!=1 for l in items):
                raise UserError('Supplier line link check failed.')
        for l in lines.filtered(lambda r:r.cover_qty):
            self.message_post(body='Stock decision · '+l._audit_summary())
        for l in lines.filtered(lambda r:not r.buy_qty):
            super(Line,l).write({'stock_done':True})
        self._state('ready')
        self.message_post(body='Supplier review complete. Drafts updated: '+(', '.join(created) or 'none')+
                          '. Stock coverage is a planning decision only. No reservations were changed.')

    def _confirm(self):
        self._lock()
        self._state('locked')

    def action_proforma(self):
        self.ensure_one()
        self.check_access('read')
        so=self.sale_id
        so.check_access('read')
        if not so or so.state=='cancel' or not so.order_line.filtered(lambda l:not l.display_type):
            raise UserError('Prepare a valid quotation first.')
        if any(not l.sale_rows for l in self.line_ids):
            raise UserError('Prepare the outstanding sales lines before printing.')
        if self.company_id.boq_positive_price and any(l.price_unit<=0 for l in so.order_line if l.dvz_boq_line_id and not l.display_type):
            raise UserError('Review sales prices before printing.')
        return self.env.ref('dvz_boq.proforma').with_context(proforma=True).report_action(so)

class Line(models.Model):
    _name='dvz.boq.line'
    _description='BOQ item'
    _check_company_auto=True
    _order='sequence,id'
    _rec_name='description'
    boq_id=fields.Many2one('dvz.boq',required=True,ondelete='restrict',index=True)
    company_id=fields.Many2one(related='boq_id.company_id',store=True)
    sequence=fields.Integer(default=10)
    display_type=fields.Selection([('line_section','Section'),('line_note','Note')])
    product_id=fields.Many2one('product.product',check_company=True,ondelete='restrict',string='Part number')
    # Old stored BOQ forms still reference these product fields during registry upgrades.
    # Keep them read-only and non-stored. Sales classifications remain on the header.
    department_id=fields.Many2one(related='product_id.dvz_product_department_id',readonly=True,store=False)
    system_id=fields.Many2one(related='product_id.dvz_product_system_id',readonly=True,store=False)
    brand_id=fields.Many2one(related='product_id.dvz_product_brand_id',readonly=True,store=False)
    description=fields.Text(required=True)
    qty=fields.Float(digits='Product Unit')
    unit_id=fields.Many2one(related='product_id.uom_id')
    vendor_id=fields.Many2one('res.partner',string='Supplier',check_company=True,ondelete='restrict')
    sale_rows=fields.One2many('sale.order.line','dvz_boq_line_id',readonly=True)
    purchase_rows=fields.One2many('purchase.order.line','dvz_boq_line_id',readonly=True)
    stock_done=fields.Boolean(readonly=True,copy=False)
    is_linked=fields.Boolean(compute='_links')
    po_fixed=fields.Boolean(compute='_links')
    status=fields.Char(compute='_links')
    remarks=fields.Char(compute='_links')
    po_name=fields.Char(compute='_links')
    so_name=fields.Char(compute='_links')
    cover_qty=fields.Float(string='Stock cover',digits='Product Unit',help='Quantity explicitly allocated outside this BOQ. No stock moves are created.')
    cover_source=fields.Selection([('free','Free stock'),('reserved','Reserved for job')],string='Source')
    cover_ref=fields.Char(string='Stock reference')
    buy_qty=fields.Float(compute='_stock',digits='Product Unit',string='To buy')
    on_hand=fields.Float(compute='_stock',digits='Product Unit')
    reserved=fields.Float(compute='_stock',digits='Product Unit')
    spare=fields.Float(compute='_stock',digits='Product Unit',string='Free')
    @api.depends('boq_id.warehouse_id','product_id','cover_qty','qty','boq_id.company_id')
    def _stock(self):
        for b in self.mapped('boq_id'):
            rows=self.filtered(lambda r:r.boq_id==b)
            wh=b.warehouse_id
            products=rows.product_id.with_company(b.company_id).with_context(
                allowed_company_ids=[b.company_id.id],location=wh.lot_stock_id.id)
            stock={p.id:(p.qty_available,p.free_qty) for p in products} if wh else {}
            for l in rows:
                l.on_hand,l.spare=stock.get(l.product_id.id,(0.,0.))
                l.reserved=l.on_hand-l.spare
                l.buy_qty=float_round(l.qty-l.cover_qty,precision_rounding=l.unit_id.rounding or 0.01)
        for l in self.filtered(lambda r:not r.boq_id):
            l.on_hand=l.reserved=l.spare=0.
            l.buy_qty=l.qty-l.cover_qty

    @api.depends('sale_rows.order_id.state','purchase_rows.order_id.state','stock_done','purchase_rows.order_id.dvz_mail_id.state')
    def _links(self):
        for l in self:
            row=l.sudo()
            so=row.sale_rows.order_id
            po=row.purchase_rows.order_id
            l.is_linked=bool(so or po or l.stock_done)
            l.po_fixed=bool(po or l.stock_done)
            l.so_name=', '.join(so.mapped('name'))
            l.po_name=', '.join(po.mapped('name')) if self.env.user.has_group('dvz_boq.manager') else False
            l.status=('Cancelled · review' if any(o.state=='cancel' for o in so) or any(o.state=='cancel' for o in po)
                      else 'Stock covered' if l.stock_done else 'PO linked' if po else 'SO linked' if so else 'New')
            l.remarks='PO created and shared with supplier' if po and all(o.state=='purchase' and o.dvz_mail_id.state=='sent' for o in po) else 'Pending'

    @api.onchange('product_id')
    def _description_change(self):
        if self.product_id:
            self.description=self.product_id.name

    @api.constrains('qty','description','product_id','display_type','cover_qty','vendor_id')
    def _valid(self):
        for l in self:
            if not (l.description or '').strip():
                raise UserError('Enter a description.')
            if l.display_type:
                if l.product_id or l.qty or l.vendor_id or l.cover_qty:
                    raise UserError('Sections and notes must contain text only.')
                continue
            if not l.product_id or not l.product_id.sale_ok or l.qty<=0 or not 0<=l.cover_qty<=l.qty:
                raise UserError('Select a saleable item, enter a positive quantity and check stock coverage.')
            for q in [l.qty,l.cover_qty]:
                if not isfinite(q) or abs(float_round(q,precision_rounding=l.unit_id.rounding)-q)>1e-8:
                    raise UserError('Use quantities valid for the product unit.')

    @api.model_create_multi
    def create(self, vals_list):
        for v in vals_list:
            if not v.get('boq_id') or {'sale_rows','purchase_rows','stock_done'} & v.keys():
                raise UserError('Select a BOQ and leave order links to the system.')
        parents=self.env['dvz.boq'].browse(list({v['boq_id'] for v in vals_list}))
        parents._edit()
        rows=super().create(vals_list)
        for b in parents:
            b._state('draft')
            b.message_post(body='Added BOQ rows: '+', '.join(rows.filtered(lambda l:l.boq_id==b).mapped('description'))[:700])
        return rows

    def write(self, vals):
        if {'boq_id','sale_rows','purchase_rows','stock_done','display_type'} & vals.keys():
            raise UserError('Line type, links and document are fixed.')
        self.boq_id._edit()
        for l in self:
            if l.po_fixed or (l.is_linked and set(vals)-{'vendor_id','cover_qty','cover_ref','cover_source'}):
                raise UserError('The linked row is protected. Add a new item for additional scope.')
        before={l.id:l._audit_summary() for l in self}
        result=super().write(vals)
        for b in self.boq_id:
            for l in self.filtered(lambda r:r.boq_id==b):
                b.message_post(body=f'Line {l.id} · {before[l.id]} → {l._audit_summary()}')
        return result

    def _audit_summary(self):
        return ' | '.join([self.product_id.display_name or self.display_type or '',self.description or '',
                          str(self.qty),self.vendor_id.display_name or '',str(self.cover_qty),
                          self.cover_source or '',self.cover_ref or ''])

    def unlink(self):
        self.boq_id._edit()
        if any(self.mapped('is_linked')):
            raise UserError('Linked rows cannot be deleted.')
        for b in self.boq_id:
            b.message_post(body='Removed unlinked rows: '+', '.join(self.filtered(lambda l:l.boq_id==b).mapped('description'))[:700])
        return super().unlink()

    def _values(self,sale):
        vals=dict(name=self.description,dvz_boq_line_id=self.id)
        if self.display_type:
            return dict(vals,display_type=self.display_type)
        return dict(vals,product_id=self.product_id.id,product_uom_id=self.product_id.uom_id.id,
                    analytic_distribution={str(self.boq_id.analytic_id.id):100.0},
                    **{('product_uom_qty' if sale else 'product_qty'):self.qty if sale else self.buy_qty})

class Company(models.Model):
    _inherit='res.company'
    # Dependency checks read partner_id before the upgrade creates BOQ columns.
    boq_require_class=fields.Boolean(prefetch=False,string='Require Department, System and Brand')
    boq_reuse_rfqs=fields.Boolean(prefetch=False,string='Append to matching draft RFQs',default=True)
    boq_allow_cover=fields.Boolean(prefetch=False,string='Allow documented stock coverage',default=True)
    boq_supplement=fields.Boolean(prefetch=False,string='Allow supplementary quotations',default=False)
    boq_positive_price=fields.Boolean(prefetch=False,string='Require positive BOQ prices',default=True)

class Settings(models.TransientModel):
    _inherit='res.config.settings'
    boq_require_class=fields.Boolean(related='company_id.boq_require_class',readonly=False)
    boq_reuse_rfqs=fields.Boolean(related='company_id.boq_reuse_rfqs',readonly=False)
    boq_allow_cover=fields.Boolean(related='company_id.boq_allow_cover',readonly=False)
    boq_supplement=fields.Boolean(related='company_id.boq_supplement',readonly=False)
    boq_positive_price=fields.Boolean(related='company_id.boq_positive_price',readonly=False)
