# Run inside Odoo shell. Dry run by default; DVZ_APPLY=1 enables writes.
import csv, os, collections, json
from pathlib import Path
base = Path(os.environ.get('DVZ_CSV_DIR','/home/ubuntu/product_migration'))
assert env.cr.dbname == 'aala_tech_production', 'Wrong target database'
def read(name):
    with (base/name).open(encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))
old, new = read('odoo16_products.csv'), read('odoo19_products.csv')
def norm(v): return (v or '').strip().casefold()
def name(v):
    try:
        x=json.loads(v)
        if isinstance(x,dict): return norm(x.get('en_US'))
    except (ValueError,TypeError): pass
    return norm(v)
def index(rows):
    d=collections.defaultdict(list)
    for r in rows:
        if norm(r['internal_reference']): d[norm(r['internal_reference'])].append(r)
    return d
a,b=index(old),index(new)
apply=os.environ.get('DVZ_APPLY')=='1'
report=[]; plans=collections.defaultdict(list)
for r in old:
    k=norm(r['internal_reference']); matches=b.get(k,[])
    if not k or len(a[k])!=1 or len(matches)!=1:
        report.append([r['product_id'],'','unmatched or ambiguous reference']); continue
    t=matches[0]
    if name(r['product_name'])!=name(t['product_name']):
        report.append([r['product_id'],t['product_id'],'name mismatch']); continue
    plans[int(t['template_id'])].append((r,t))
P=env['product.template'].sudo().with_context(active_test=False)
def master(model,label,extra=None):
    if not label: return False
    M=env[model].sudo().with_context(active_test=False); extra=extra or {}
    found=M.search([('name','=ilike',label)]+[(k,'=',v) for k,v in extra.items()])
    found=found.filtered(lambda x:norm(x.name)==norm(label))
    if len(found)>1: raise ValueError('Duplicate master: '+label)
    return (found or M.create(dict(name=label,**extra))).id
for tid, pairs in plans.items():
    vals=set((r['department'].strip(),r['system'].strip(),r['brand'].strip()) for r,t in pairs)
    if len(vals)!=1:
        report.append(['',tid,'conflicting template classifications']); continue
    d,s,brand=next(iter(vals)); rec=P.browse(tid).exists()
    if not rec or any(not rec.product_variant_ids.filtered(lambda v:v.id==int(t['product_id']) and norm(v.default_code)==norm(t['internal_reference'])) for r,t in pairs):
        report.append(['',tid,'live identity mismatch']); continue
    if rec.dvz_product_department_id or rec.dvz_product_system_id or rec.dvz_product_brand_id:
        report.append(['',tid,'existing classification preserved']); continue
    if norm(brand) in ('all','allhon') or norm(brand).startswith('all /'): brand=''
    if apply:
        dep=master('dvz.product.department',d)
        sys=master('dvz.product.system',s,{'department_id':dep}) if dep else False
        br=master('dvz.product.brand',brand)
        rec.write({'dvz_product_department_id':dep,'dvz_product_system_id':sys,'dvz_product_brand_id':br})
    report.append(['',tid,'updated' if apply else 'eligible'])
with (base/('migration_applied.csv' if apply else 'migration_preview.csv')).open('w',newline='',encoding='utf-8') as f:
    w=csv.writer(f); w.writerow(['old_product_id','target_id','status']); w.writerows(report)
print(collections.Counter(r[2] for r in report))
if apply: env.cr.commit()
else: env.cr.rollback()
