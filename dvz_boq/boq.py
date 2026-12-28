from math import isfinite
from odoo.tools.float_utils import float_round
from odoo import api, fields, models, Command
from odoo.exceptions import UserError, AccessError

class Boq(models.Model):
    _name='dvz.boq'
    _description='Project bill of quantities'
    _order='id desc'
    _inherit=['mail.thread']
    _check_company_auto=True

    name=fields.Char(default='New',readonly=True,copy=False,required=True,index=True)
    company_id=fields.Many2one('res.company',default=lambda s:s.env.company,required=True,readonly=True)
    partner_id=fields.Many2one('res.partner',string='Customer',required=True,check_company=True,ondelete='restrict')
    project=fields.Char(required=True)
    analytic_id=fields.Many2one('account.analytic.account',string='Analytical code',check_company=True,ondelete='restrict')
    area=fields.Char()
    sale_id=fields.Many2one('sale.order',readonly=True,copy=False,check_company=True,ondelete='restrict',index=True)
    line_ids=fields.One2many('dvz.boq.line','boq_id',copy=False)
    purchase_ids=fields.One2many('purchase.order','dvz_boq_id',readonly=True,copy=False)
    state=fields.Selection([('draft','Editing'),('ready','Draft orders prepared'),('locked','Locked')],default='draft',readonly=True,copy=False,tracking=True)
    auto_email=fields.Boolean(string='Queue supplier email on PO confirmation',copy=False,tracking=True)
    cc_ids=fields.Many2many('res.users',string='Internal CC',domain=[('share','=',False)],tracking=True)
    _number=models.Constraint('unique(name)','Duplicate BOQ number.')
    _order_link=models.Constraint('unique(sale_id)','Sales order already linked.')

    @api.model_create_multi
    def create(self, vals_list):
        for v in vals_list:
            v.update(company_id=self.env.company.id,name=self.env['ir.sequence'].next_by_code('dvz.boq'),
                     sale_id=False,state='draft',purchase_ids=[],auto_email=False,cc_ids=[])
        records=super().create(vals_list)
        for b in records:
            values=dict(partner_id=b.partner_id.id,company_id=b.company_id.id,origin=b.name,order_line=[])
            so=self.env['sale.order'].with_context({},allowed_company_ids=[b.company_id.id]).create(values)
            if so.state!='draft' or so.order_line:
                raise UserError('The new quotation must be empty and in draft.')
            super(Boq,b).write({'sale_id':so.id})
        return records

    def _lock(self):
        for b in self.sorted('id'):
            self.env.cr.execute('SELECT id FROM dvz_boq WHERE id=%s FOR UPDATE',[b.id])
        self.invalidate_recordset(['state','line_ids','purchase_ids'])

    def _edit(self):
        self.check_access('write')
        self._lock()
        if any(b.state!='draft' for b in self):
            raise UserError('Use Edit BOQ before changing prepared drafts. Confirmed work is locked.')

    def _manager(self):
        if not self.env.user.has_group('dvz_boq.manager'):
            raise AccessError('BOQ Manager required.')
        self.check_access('write')

    def write(self, vals):
        if {'partner_id','company_id','name','state','sale_id','purchase_ids'} & vals.keys():
            raise UserError('Customer and document links are fixed after registration.')
        if {'auto_email','cc_ids'} & vals.keys():
            self._manager()
        if {'project','area','analytic_id','line_ids','cc_ids','auto_email'} & vals.keys():
            self._edit()
        return super().write(vals)

    def _state(self, value):
        super(Boq,self).write({'state':value})

    def _orders(self):
        return self.purchase_ids.filtered(lambda p:p.state!='cancel')

    def _drafts(self):
        if self.env.company!=self.company_id or self.sale_id.state!='draft' or any(p.state!='draft' for p in self._orders()):
            raise UserError('Select the BOQ company. All linked orders must still be unsent drafts.')
        if self.sale_id.partner_id!=self.partner_id:
            raise UserError('Restore the linked quotation customer.')

    def action_prepare(self):
        self.ensure_one()
        self._manager()
        self._edit()
        self._drafts()
        if set(self.sudo().purchase_ids.ids)!=set(self.purchase_ids.ids):
            raise UserError('Full access to this BOQ’s purchase orders is required.')
        if not self.line_ids or self.sale_id.order_line or self._orders():
            raise UserError('Add BOQ items. The linked quotation must be empty and no active PO may exist.')
        if not self.analytic_id:
            raise UserError('Select the analytical account before preparing orders.')
        vendors={}
        sale_lines=[]
        for line in self.line_ids:
            line._valid()
            if not line.vendor_id or not line.product_id.purchase_ok or not line.product_id.sale_ok:
                raise UserError('Choose a supplier and a saleable, purchasable product on each line.')
            vendors.setdefault(line.vendor_id,[]).append(Command.create(line._values(False)))
            sale_lines.append(Command.create(line._values(True)))
        so=self.sale_id
        values={'order_line':sale_lines}
        if 'analytic_account_id' in so._fields and so._fields['analytic_account_id'].comodel_name=='account.analytic.account':
            values['analytic_account_id']=self.analytic_id.id
        so.write(values)
        for vendor,lines in vendors.items():
            self.env['purchase.order'].with_context({},allowed_company_ids=[self.company_id.id]).create({
                'partner_id':vendor.id,'company_id':self.company_id.id,'origin':self.name,
                'dvz_boq_id':self.id,'order_line':lines})
        self._state('ready')
        self._verify()
        self.message_post(body='Draft orders prepared. Review prices, taxes and delivery dates before confirming.')

    def _verify(self):
        self.ensure_one()
        if self.sale_id.state=='cancel' or self.state not in ('ready','locked') or not self.line_ids or self.sale_id.partner_id!=self.partner_id:
            raise UserError('Prepare this BOQ and verify the customer first.')
        pos=self._orders()
        if len(pos)!=len(self.line_ids.vendor_id) or set(pos.partner_id.ids)!=set(self.line_ids.vendor_id.ids):
            raise UserError('The supplier orders do not match this BOQ.')
        for sale,rows in [(True,self.sale_id.order_line),(False,pos.order_line)]:
            actual=rows.filtered(lambda l:not l.display_type)
            if len(actual)!=len(self.line_ids) or set(actual.dvz_boq_line_id.ids)!=set(self.line_ids.ids):
                raise UserError('Order items differ from the BOQ. Restore them before continuing.')
            for r in actual:
                line=r.dvz_boq_line_id
                qty=r.product_uom_qty if sale else r.product_qty
                if (r.product_id!=line.product_id or r.product_uom_id!=line.product_id.uom_id or
                    abs(qty-line.qty)>1e-8 or r.name!=line.description or
                    (not sale and r.order_id.partner_id!=line.vendor_id) or
                    (r.analytic_distribution or {}).get(str(self.analytic_id.id))!=100):
                    raise UserError('Check product, description, quantity, unit, supplier and analytics against '+self.name)

    def action_reopen(self):
        self.ensure_one()
        self._manager()
        self._lock()
        self._drafts()
        if self.state!='ready' or set(self.sudo().purchase_ids.ids)!=set(self.purchase_ids.ids):
            raise UserError('Only prepared drafts can be reopened.')
        self._verify()
        if self.sale_id.order_line.filtered('display_type') or self._orders().order_line.filtered('display_type'):
            raise UserError('Move any manually added order notes to the BOQ before resetting.')
        for po in self._orders():
            po.button_cancel()
        self.sale_id.order_line._remove_boq_draft()
        self._state('draft')
        self.message_post(body='Returned to editing. Supplier drafts cancelled and generated sales lines cleared.')

    def _confirm(self):
        self._lock()
        self._verify()
        if self.state=='ready':
            self._state('locked')

class Line(models.Model):
    _name='dvz.boq.line'
    _description='BOQ item'
    _check_company_auto=True
    _order='sequence,id'
    _rec_name='product_id'
    boq_id=fields.Many2one('dvz.boq',required=True,ondelete='restrict',index=True)
    company_id=fields.Many2one(related='boq_id.company_id',store=True)
    sequence=fields.Integer(default=10)
    product_id=fields.Many2one('product.product',required=True,check_company=True,ondelete='restrict',string='Part number')
    department_id=fields.Many2one(related='product_id.dvz_product_department_id')
    system_id=fields.Many2one(related='product_id.dvz_product_system_id')
    brand_id=fields.Many2one(related='product_id.dvz_product_brand_id')
    description=fields.Text(required=True)
    qty=fields.Float(required=True,digits='Product Unit')
    unit_id=fields.Many2one(related='product_id.uom_id')
    vendor_id=fields.Many2one('res.partner',string='Supplier',check_company=True,ondelete='restrict')
    remarks=fields.Char(compute='_remarks')
    po_name=fields.Char(compute='_remarks')
    @api.depends('boq_id.purchase_ids.state','boq_id.purchase_ids.dvz_mail_id.state','vendor_id')
    def _remarks(self):
        for l in self:
            po=l.boq_id.sudo().purchase_ids.filtered(lambda p:p.state!='cancel' and p.partner_id.id==l.vendor_id.id)[:1]
            l.po_name=po.name or False
            l.remarks='PO created and shared with supplier' if po and po.state=='purchase' and po.dvz_mail_id.state=='sent' else 'Pending'

    @api.onchange('product_id')
    def _description_change(self):
        self.description=self.product_id.name

    @api.constrains('qty','description','product_id')
    def _valid(self):
        for l in self:
            if not isfinite(l.qty) or l.qty<=0 or not (l.description or '').strip() or abs(float_round(l.qty,precision_rounding=l.product_id.uom_id.rounding)-l.qty)>1e-8:
                raise UserError('Enter a description and a positive quantity valid for the product unit.')

    @api.model_create_multi
    def create(self, vals_list):
        for v in vals_list:
            if not v.get('boq_id'):
                raise UserError('Select a BOQ.')
        self.env['dvz.boq'].browse(list({v['boq_id'] for v in vals_list}))._edit()
        return super().create(vals_list)

    def write(self, vals):
        if 'boq_id' in vals:
            raise UserError('A line cannot be moved between BOQs.')
        self.boq_id._edit()
        return super().write(vals)

    def unlink(self):
        self.boq_id._edit()
        return super().unlink()

    def _values(self,sale):
        return {'product_id':self.product_id.id,'product_uom_id':self.product_id.uom_id.id,
                'name':self.description,('product_uom_qty' if sale else 'product_qty'):self.qty,
                'dvz_boq_line_id':self.id,'analytic_distribution':{str(self.boq_id.analytic_id.id):100.0}}
