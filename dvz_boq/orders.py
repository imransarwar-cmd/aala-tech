from odoo import api, fields, models, Command, tools
from odoo.exceptions import UserError
from markupsafe import Markup
import base64
import logging

_logger=logging.getLogger(__name__)

class Sale(models.Model):
    _inherit='sale.order'

    def write(self,vals):
        if vals.get('state')=='sale' and self:
            for b in self.env['dvz.boq'].sudo().search([('sale_id','in',self.filtered(lambda s:s.state!='sale').ids)]):
                if 'order_line' in vals or 'partner_id' in vals:
                    raise UserError('Save sales changes separately before confirmation.')
                if any(l.price_unit<=0 for l in b.sale_id.order_line if not l.display_type):
                    raise UserError('Check sales prices before confirming the BOQ quotation.')
                b._confirm()
        return super().write(vals)

class SaleLine(models.Model):
    _inherit='sale.order.line'
    dvz_boq_line_id=fields.Many2one('dvz.boq.line',copy=False,readonly=True,index=True,ondelete='set null')

class PurchaseLine(models.Model):
    _inherit='purchase.order.line'
    dvz_boq_line_id=fields.Many2one('dvz.boq.line',copy=False,readonly=True,index=True,ondelete='set null')

class Purchase(models.Model):
    _inherit='purchase.order'
    dvz_boq_id=fields.Many2one('dvz.boq',copy=False,readonly=True,index=True,ondelete='restrict')
    dvz_mail_id=fields.Many2one('mail.mail',copy=False,readonly=True,ondelete='set null',groups='base.group_system')
    dvz_delivery=fields.Char(compute='_delivery',string='Supplier email')

    @api.depends('dvz_mail_id.state','state')
    def _delivery(self):
        for po in self:
            m=po.sudo().dvz_mail_id
            po.dvz_delivery={'sent':'Shared with supplier','outgoing':'Pending · queued','exception':'Pending · failed'}.get(m.state,'Pending')

    @api.model_create_multi
    def create(self,vals_list):
        for v in vals_list:
            if v.get('dvz_mail_id') or self.env.context.get('default_dvz_mail_id'):
                raise UserError('Email links cannot be supplied on creation.')
            if v.get('dvz_boq_id') or self.env.context.get('default_dvz_boq_id'):
                b=self.env['dvz.boq'].browse(v.get('dvz_boq_id') or self.env.context.get('default_dvz_boq_id'))
                b._manager()
                b._edit()
                if v.get('state','draft')!='draft':
                    raise UserError('Start with a draft purchase order.')
        orders=super().create(vals_list)
        for p in orders.filtered('dvz_boq_id'):
            if p.company_id!=p.dvz_boq_id.company_id or p.state!='draft':
                raise UserError('Check BOQ company and state.')
        return orders

    def write(self,vals):
        if {'dvz_mail_id','dvz_boq_id'} & vals.keys():
            raise UserError('BOQ links are managed automatically.')
        entering=self.browse()
        if vals.get('state')=='purchase':
            entering=self.filtered(lambda p:p.dvz_boq_id and p.state!='purchase')
            for p in entering:
                if 'order_line' in vals or 'partner_id' in vals:
                    raise UserError('Save purchase changes separately before confirmation.')
                if any(l.price_unit<=0 for l in p.order_line if not l.display_type):
                    raise UserError('Check supplier prices before confirming the BOQ order.')
                p.sudo().dvz_boq_id._confirm()
        result=super().write(vals)
        for p in entering:
            if p.sudo().dvz_boq_id.auto_email:
                try:
                    with self.env.cr.savepoint():
                        p._queue_boq()
                except Exception:
                    _logger.exception('BOQ email pending for purchase %s',p.id)
                    p.message_post(body='BOQ supplier email pending. Check supplier and CC addresses, PDF and outgoing email settings.')
        return result

    def _queue_boq(self):
        self.ensure_one()
        self.check_access('write')
        self.env.cr.execute('SELECT id FROM purchase_order WHERE id=%s FOR UPDATE',[self.id])
        self.invalidate_recordset(['dvz_mail_id','state'])
        p=self.sudo()
        if not p.dvz_boq_id or p.state!='purchase':
            raise UserError('Confirm the linked purchase order first.')
        if p.dvz_mail_id and p.dvz_mail_id.state not in ('exception','cancel'):
            raise UserError('Already queued or shared. Check the mail queue.')
        p.dvz_boq_id._verify()
        def address(raw):
            value=tools.email_normalize(raw or '')
            if not value:
                raise UserError('A valid supplier or internal email address is missing.')
            return value
        recipient=address(self.partner_id.email)
        users=p.dvz_boq_id.cc_ids
        if any(u.share or not u.active or p.company_id not in u.company_ids for u in users):
            raise UserError('Check internal CC accounts.')
        cc=sorted({address(u.email) for u in users}-{recipient})
        report=self.env.ref('purchase.action_report_purchase_order',raise_if_not_found=False)
        if not report:
            report=self.env['ir.actions.report'].sudo().search([('model','=','purchase.order'),('report_name','=','purchase.report_purchaseorder')],limit=1)
        if not report or report.model!='purchase.order':
            raise UserError('Configure the standard purchase order PDF before sending.')
        pdf,fmt=self.env['ir.actions.report']._render_qweb_pdf(report.id,res_ids=self.ids)
        if fmt!='pdf' or not pdf.startswith(b'%PDF'):
            raise UserError('Unable to generate purchase order PDF.')
        attachment=self.env['ir.attachment'].create(dict(name=self.name.replace('/','-')+'.pdf',
            datas=base64.b64encode(pdf),mimetype='application/pdf',res_model=self._name,res_id=self.id))
        if p.dvz_mail_id and p.dvz_mail_id.state=='exception':
            p.dvz_mail_id.write({'state':'cancel'})
        mail=self.env['mail.mail'].sudo().with_context({}).create({
            'model':self._name,'res_id':self.id,'auto_delete':False,
            'email_from':address(self.company_id.email or self.env.user.email),
            'email_to':recipient,'email_cc':', '.join(cc),'subject':'Purchase Order '+self.name,
            'body_html':Markup('<p>Dear Supplier,</p><p>Please find attached purchase order %s. Kindly confirm receipt and the expected delivery date.</p><p>Regards,<br/>%s</p>') % (self.name,self.company_id.name),
            'attachment_ids':[Command.link(attachment.id)]})
        super(Purchase,p).write({'dvz_mail_id':mail.id})
        self.message_post(body='BOQ purchase order PDF queued for '+recipient)

class Boq(models.Model):
    _inherit='dvz.boq'
    def action_queue(self):
        self.ensure_one()
        self._manager()
        self._lock()
        pending=self._orders().filtered(lambda p:p.state=='purchase' and
            (not p.sudo().dvz_mail_id or p.sudo().dvz_mail_id.state in ('exception','cancel')))
        if not pending:
            raise UserError('No confirmed orders are waiting for a new email.')
        for po in pending:
            po._queue_boq()

def _guard_items(lines, values=None):
    protected={'order_id','product_id','product_uom_id','product_qty','product_uom_qty','name','dvz_boq_line_id','analytic_distribution'}
    if values is not None and not protected.intersection(values):
        return
    for line in lines.sudo().filtered('dvz_boq_line_id'):
        if line.order_id.state=='cancel':
            continue
        if values is not None:
            def same(key):
                if key not in line._fields:
                    return True
                old=line[key]
                return (old.id if line._fields[key].type=='many2one' else old)==values[key]
            if all(same(k) for k in protected.intersection(values)):
                continue
        raise UserError('Change this item through Project BOQ → Edit BOQ. Confirmed items are locked.')

class GuardSale(models.Model):
    _inherit='sale.order.line'

    def write(self,vals):
        _guard_items(self,vals)
        return super().write(vals)

    def unlink(self):
        _guard_items(self)
        return super().unlink()

    def _remove_boq_draft(self):
        return super().unlink()

class GuardPurchase(models.Model):
    _inherit='purchase.order.line'

    def write(self,vals):
        _guard_items(self,vals)
        return super().write(vals)

    def unlink(self):
        _guard_items(self)
        return super().unlink()
