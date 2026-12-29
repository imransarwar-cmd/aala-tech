import base64
from collections import defaultdict
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from .engine import summary, classify, CONFIRMED, RFQ
from .excel import workbook, missing_products


def labels(record, name):
    return record[name].mapped('display_name') if name in record._fields else []

def project(order):
    for f in ('dvz_confirmed_project_name','dvz_project_name','project','project_id','dvz_project_reference'):
        if f in order._fields and order[f]:
            return str(getattr(order[f],'display_name',order[f]))
    return ''

def analytics(line):
    values={int(x) for key in (line.analytic_distribution or {}) for x in key.split(',') if x.isdigit()}
    order=line.order_id
    if 'analytic_account_id' in order._fields and order.analytic_account_id:
        values.add(order.analytic_account_id.id)
    return values

def relations(record, model, names):
    return {i for n in names if getattr(record._fields.get(n),'comodel_name',None)==model for i in record[n].ids}

def qty(line, value):
    return line.product_uom_id._compute_quantity(value,line.product_id.uom_id,round=False)

def date_of(rec):
    return fields.Datetime.context_timestamp(rec,rec.date_order).date() if rec.date_order else None

class Match(models.Model):
    _name='dvz.po.tracker.match'
    _description='Verified purchase line assignment'
    # No direct CRUD grants. Only the restricted review method writes these links.
    sale_line_id=fields.Many2one('sale.order.line',required=True,ondelete='cascade',index=True)
    purchase_line_id=fields.Many2one('purchase.order.line',required=True,ondelete='cascade',index=True)
    product_id=fields.Many2one('product.product',required=True,ondelete='cascade')
    company_id=fields.Many2one('res.company',required=True,ondelete='cascade')
    reviewer_id=fields.Many2one('res.users',required=True)
    reason=fields.Char(required=True)
    _unique_po=models.Constraint('UNIQUE(purchase_line_id)','Purchase line already assigned. Refresh the report.')

class Tracker(models.AbstractModel):
    _name='dvz.po.tracker'
    _description='Sales order procurement coverage'

    @api.model
    def _can_review(self):
        return self.env.user.has_group('purchase.group_purchase_manager')

    @api.model
    def _guard(self,review=False):
        if not self.env.user.has_group('base.group_user'):
            raise AccessError('Sign in as an internal user to open PO Tracker.')
        if review and not self._can_review():
            raise AccessError('Only Purchase managers can change tracker links.')
        for model in ('sale.order','sale.order.line','purchase.order','purchase.order.line',
                      'product.product','stock.move','stock.quant'):
            self.env[model].check_access('read')

    @api.model
    def _sales(self,ids=None):
        self._guard()
        domain=[('company_id','=',self.env.company.id),('order_id.state','in',['sale','done']),
                ('display_type','=',False),('product_id','!=',False),('product_id.type','!=','service'),
                ('is_downpayment','=',False),('product_uom_qty','>',0)]
        if ids is not None:
            if not isinstance(ids,list) or any(type(n)!=int or n<=0 for n in ids):
                raise UserError('Invalid selection.')
            domain.append(('id','in',ids))
        return self.env['sale.order.line'].search(domain,order='id desc')

    @api.model
    def _supply(self, sales):
        company=self.env.company.id
        products=sales.product_id.ids
        pol=self.env['purchase.order.line'].search([
            ('company_id','=',company),('display_type','=',False),('product_id','in',products)
        ],order='id desc')
        links={m.purchase_line_id.id:m for m in self.env['dvz.po.tracker.match'].sudo().search([
            ('company_id','=',company),('purchase_line_id','in',pol.ids)])}
        # Include visible links outside the filtered selection to detect shared purchases.
        recorded=defaultdict(set)
        if 'dvz_source_purchase_line_ids' in sales._fields:
            src=self.env['sale.order.line'].search([('company_id','=',company),
                ('product_id','in',products),('dvz_source_purchase_line_ids','!=',False)])
            for l in src:
                for pk in l.dvz_source_purchase_line_ids.ids:
                    recorded[pk].add(l.id)
        result=defaultdict(list)
        for p in pol:
            order=p.order_id
            owners=relations(p,'sale.order.line',('sale_line_id','sale_order_line_id','x_sale_line_id'))
            evidence=['SO line link'] if owners else []
            dest=p.move_ids.move_dest_ids
            if 'move_dest_ids' in p._fields:
                dest |= p.move_dest_ids
            moves=(dest | p.move_ids).filtered(lambda m:m.state!='cancel' and m.product_id==p.product_id)
            if moves.sale_line_id:
                owners.update(moves.sale_line_id.ids)
                evidence.append('Stock move')
            if p.id in recorded:
                owners.update(recorded[p.id])
                evidence.append('Recorded supply')
            headers=relations(order,'sale.order',('sale_id','sale_order_id','x_sale_order_id','dvz_sale_order_id','sale_order_ids'))
            m=links.get(p.id)
            if m:
                owners.add(m.sale_line_id.id)
                evidence.append('Reviewer')
                if m.product_id.id!=p.product_id.id:
                    owners.add(-1)
            result[p.product_id.id].append(dict(
                company=company,product=p.product_id.id,id=p.id,po_id=order.id,ref=order.name,
                vendor=order.partner_id.display_name,date=str(date_of(order) or ''),state=order.state,
                origin=order.origin or '',project=project(order),accounts=analytics(p),
                qty=qty(p,p.product_qty),received=qty(p,p.qty_received),owners=owners,orders=headers,
                evidence=' + '.join(evidence),manual=m.sale_line_id.id if m else 0,
                by=m.reviewer_id.display_name if m else '',reason=m.reason if m else ''))
        owner_ids={sid for ps in result.values() for p in ps for sid in p['owners'] if sid>0}
        visible=self.env['sale.order.line'].search([('company_id','=',company),('id','in',list(owner_ids))])
        owner_labels={l.id:l.order_id.name+' / #'+str(l.id) for l in visible}
        for ps in result.values():
            for item in ps:
                item['linked_so']=', '.join(owner_labels[sid] for sid in sorted(item['owners']) if sid in owner_labels)
        return result

    @api.model
    def _demand(self,l):
        o=l.order_id
        product=l.product_id
        unit=product.uom_id
        dt=date_of(o)
        reserved=0.0
        for move in l.move_ids:
            if (move.state in ('assigned','partially_available') and move.location_dest_id.usage=='customer'
                    and move.location_id.usage=='internal' and move.product_id==product):
                reserved+=move.product_uom._compute_quantity(move.quantity,unit,round=False)
        stock=0.0
        cap=None
        if (getattr(l,'dvz_source_override',False) and l.dvz_source_product_id==product
                and l.dvz_source_uom_id==l.product_uom_id
                and abs(l.dvz_source_ordered_at_entry-l.product_uom_qty)<1e-8):
            if 0<=l.dvz_manual_stock_qty<=l.product_uom_qty and 0<=l.dvz_manual_purchase_qty<=l.product_uom_qty-l.dvz_manual_stock_qty+1e-8:
                stock=qty(l,l.dvz_manual_stock_qty)
                if l.dvz_source_purchase_line_ids:
                    cap=qty(l,l.dvz_manual_purchase_qty)
        return dict(id=l.id,line=l.id,company=o.company_id.id,product=product.id,order_id=o.id,so=o.name,
            part=product.default_code or '—',desc=product.name or l.name or product.display_name,unit=unit.display_name,rounding=unit.rounding,
            customer=o.partner_id.display_name,project=project(o),date=str(dt or ''),
            age=max(0,(fields.Date.context_today(l)-dt).days) if dt else 0,
            departments=labels(o,'dvz_department_ids'),systems=labels(o,'dvz_system_ids'),
            brands=labels(o,'brand_ids'),salesperson=o.user_id.display_name or '',
            accounts=analytics(l),qty=qty(l,l.product_uom_qty),delivered=max(0,qty(l,l.qty_delivered)),
            reserved=reserved,stock=stock,purchase_cap=cap)

    @api.model
    def _build(self,ids=None,details=False):
        sales=self._sales(ids)
        purchases=self._supply(sales)
        if details and sum(len(purchases[l.product_id.id]) for l in sales)>100000:
            raise UserError('Over 100,000 purchase history rows. Filter by order, project or date before exporting.')
        # One snapshot per variant. Never allocate shared balances to sales lines.
        balances=self.env['stock.quant']._read_group(
            [('company_id','=',self.env.company.id),('location_id.usage','=','internal'),
             ('product_id','in',sales.product_id.ids)],
            ['product_id'], ['quantity:sum','reserved_quantity:sum']) if sales else []
        inventory={product.id:(total,held) for product,total,held in balances}
        rows=[]; history=[]
        for l in sales:
            s=self._demand(l)
            s["on_hand"],s["held"]=inventory.get(s["product"],(0.0,0.0))
            row,detail=summary(s,purchases[s['product']],details)
            rows.append(row)
            if details:
                for item in detail:
                    own=item['manual']==l.id
                    item['manual']=own
                    if not own:
                        item['by']=item['reason']=''
                    history.append(dict(item,**{k:s[k] for k in ('so','line','part','desc','unit')}))
        return rows,history

    @api.model
    def dashboard(self):
        return {'company':self.env.company.display_name,'rows':self._build()[0],
                'reviewer':self._can_review()}

    @api.model
    def history(self,line_id):
        rows,items=self._build([line_id],True)
        if not rows:
            raise UserError('Sales line unavailable. Refresh the tracker.')
        return {'row':rows[0],'items':items}

    @api.model
    def review(self,line_id,po_line_id,reason,remove=False):
        self._guard(review=True)
        sales=self._sales([line_id])
        if not sales or type(po_line_id)!=int or not isinstance(reason,str) or not reason.strip():
            raise UserError('Choose a visible sales line and supply a reference.')
        entries=self._supply(sales).get(sales.product_id.id,[])
        p=next((x for x in entries if x['id']==po_line_id),None)
        if not p:
            raise UserError('Purchase line is unavailable.')
        MatchModel=self.env['dvz.po.tracker.match'].sudo()
        if remove:
            MatchModel.search([('company_id','=',self.env.company.id),('sale_line_id','=',line_id),
                               ('purchase_line_id','=',po_line_id)]).unlink()
        else:
            s=self._demand(sales)
            if p['owners'] or classify(s,p)[0]=='other' or p['state'] not in CONFIRMED | RFQ or p['qty']<=0:
                raise UserError('Conflicting or unavailable link. Refresh and check this purchase.')
            if p['qty']>s['qty']+s['rounding']/2:
                raise UserError('This PO line exceeds the sales quantity. Do not assign bulk purchases to one line.')
            MatchModel.create(dict(company_id=self.env.company.id,sale_line_id=line_id,
                purchase_line_id=po_line_id,product_id=sales.product_id.id,
                reviewer_id=self.env.uid,reason=reason.strip()[:240]))
        return True

    @api.model
    def export_excel(self,ids,missing_only=False):
        if self.env.ref('base.group_allow_export',raise_if_not_found=False) and not self.env.user.has_group('base.group_allow_export'):
            raise AccessError('Your Odoo user needs export permission.')
        if not ids:
            raise UserError('Select at least one line.')
        rows,history=self._build(ids,not missing_only)
        if len(rows)!=len(set(ids)):
            raise UserError('Selection has changed. Refresh the tracker.')
        if missing_only:
            return base64.b64encode(missing_products(rows,self.env.company.display_name)).decode("ascii")
        return base64.b64encode(workbook(rows,history,self.env.company.display_name)).decode('ascii')
