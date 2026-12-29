"""All inputs use product inventory units. No order or inventory writes."""

import re

CONFIRMED = {'purchase', 'done'}
RFQ = {'draft', 'sent', 'to approve'}
LABEL = {'missing':'No PO', 'check':'Check match', 'rfq':'RFQ only',
         'partial':'Partial PO', 'placed':'PO placed', 'stock':'Stock covered',
         'delivered':'Delivered', 'cancel':'Cancelled PO'}
NEXT = {'missing':'Check stock and source', 'check':'Review purchase links',
        'rfq':'Follow up RFQ', 'partial':'Check balance and open RFQs',
        'placed':'Track receipt', 'stock':'Verify allocation',
        'delivered':'Check delivery history', 'cancel':'Review cancellation'}

def reference(origin, number):
    return bool(number and re.search(r'(?<![\w./-])'+re.escape(number)+r'(?![\w./-])',origin or '',re.I))

def classify(s, p):
    owners = p['owners']
    if owners:
        if s['id'] in owners and p['orders'] and s['order_id'] not in p['orders']:
            return 'candidate','Conflicting SO header'
        if s['id'] in owners:
            return ('linked',p['evidence']) if len(owners)==1 else ('candidate','Multiple sales lines')
        return 'other','Different sales line'
    if p['orders'] and s['order_id'] not in p['orders']:
        return 'other','Different sales order'
    if p['orders']:
        return 'candidate','SO header only'
    if reference(p['origin'],s['so']):
        return 'candidate','SO in source document'
    if s['accounts'] & p['accounts']:
        return 'candidate','Shared analytic account'
    if s['project'] and s['project'].strip().casefold()==p['project'].strip().casefold():
        return 'candidate','Same project'
    return 'possible','Product only'

def summary(s, purchases, history=False):
    eps=s['rounding']/2
    po=rfq=received=0.0
    review=cancel=False
    refs=[]; suppliers=[]; detail=[]; possible=0
    for p in purchases:
        if (p['company'],p['product'])!=(s['company'],s['product']):
            continue
        kind,why=classify(s,p)
        state=p['state']
        qty=max(0,p['qty'])
        linked=kind=='linked'
        counted=qty if linked and state in CONFIRMED else 0
        if counted and s.get('purchase_cap') is not None:
            counted=min(counted,max(0,s['purchase_cap']-po))
            if counted+eps<qty:
                why+=' (recorded split limit)'
                review=True
        po+=counted
        if linked and state in CONFIRMED:
            received+=min(counted,max(0,p['received']))
        if linked and state in RFQ:
            rfq+=qty
        if kind in ('possible','candidate') and state in CONFIRMED | RFQ and qty>eps:
            review=True
            possible+=1
        if kind in ('linked','candidate'):
            cancel |= state=='cancel'
            refs.append(p['ref'])
            suppliers.append(p['vendor'])
        if history:
            detail.append({k:p[k] for k in ('id','po_id','ref','vendor','date','state','qty','received','origin','manual','by','reason')} |
                          dict(linked_so=p.get('linked_so',''),kind=kind,why=why,counted=counted,can_link=not p['owners'] and kind!='other'
                               and state in CONFIRMED | RFQ and eps<qty<=s['qty']+eps))
    # Delivered quantities can overlap with received POs. Only stock assigned
    # independently of a PO is added to confirmed purchases.
    demand=s['qty']
    stock=min(demand,max(0,s['stock']))
    covered=max(s['delivered'],po+stock)
    due=max(0,demand-covered)
    if due<eps:
        due=0
    if po+eps>=demand:
        code='placed'
    elif s['delivered']+eps>=demand:
        code='delivered'
    elif not due:
        code='stock'
    elif po>eps:
        code='partial'
    elif rfq>eps:
        code='rfq'
    elif review:
        code='check'
    elif cancel:
        code='cancel'
    else:
        code='missing'
    result={k:v for k,v in s.items() if k not in ('accounts','rounding')}
    result.update(placement="No confirmed PO" if po<=eps else ("Full PO" if code=="placed" else "Some PO quantity"),code=code,status=LABEL[code],po=po,rfq=rfq,received=received,open=due,
                  possible=possible,refs=list(dict.fromkeys(refs)),suppliers=sorted(set(suppliers)),
                  next='Review purchase history' if due and review else NEXT[code])
    return result,detail
