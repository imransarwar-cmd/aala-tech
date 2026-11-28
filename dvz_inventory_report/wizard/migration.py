import base64
import csv
import io
import hashlib
from collections import defaultdict
from odoo import fields, models, _
from odoo.exceptions import UserError

DEPTS = {'bms':'Control & Automation','knx':'Control & Automation','low current':'Extra Low Voltage (ELV)','security':'Extra Low Voltage (ELV)','fire alarm':'Extra Low Voltage (ELV)','mep':'Mechanical, Electrical & Plumbing (MEP)'}
SYSTEMS = {'bms':'Building Management System','honeywell trend controllers':'Building Management System','knx':'KNX Lighting Controls','knx lighting':'KNX Lighting Controls','cctv':'CCTV Surveillance System','cctv system':'CCTV Surveillance System','acs':'Access Control System','fas':'Fire Alarm System','fire alarm':'Fire Alarm System','pava':'Public Address System','public address':'Public Address System','audio visual system':'Audio Visual Systems','networking system':'Data Network','network':'Data Network','disabled toilet panic alarm system':'Panic and Disable Alarm System','disabled toilet alarm system':'Panic and Disable Alarm System','panic alarm system':'Panic and Disable Alarm System','emergency lighting system':'Emergency Lighting & Central Battery Systems'}

def norm(value):
    return ' '.join((value or '').split()).casefold()

class ClassificationMigration(models.TransientModel):
    _name = 'inventory.classification.migration'
    _description = 'Legacy Product Classification Migration'
    source = fields.Binary(required=True, attachment=False, help='CSV exported from the Odoo 16 database using the supplied SQL script.')
    source_name = fields.Char()
    preview_token = fields.Char(readonly=True)
    summary = fields.Text(readonly=True)
    result = fields.Binary(readonly=True, attachment=False)
    result_name = fields.Char(readonly=True)

    def _run(self, apply=False):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Inventory manager access required.'))
        try:
            raw = base64.b64decode(self.source or b'', validate=True)
            reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
            required = {'product_id','template_id','code','name','department','system','brand'}
            if not required.issubset(reader.fieldnames or []):
                raise ValueError('Missing CSV columns')
            rows = list(reader)
            ids = [int(r['product_id']) for r in rows]
            if any(int(r['template_id']) <= 0 for r in rows):
                raise ValueError('Invalid template ID')
            if len(ids) != len(set(ids)) or any(i <= 0 for i in ids):
                raise ValueError('Duplicate or invalid source IDs')
        except (ValueError, TypeError, UnicodeError, csv.Error) as exc:
            raise UserError(_('Invalid source CSV: %s') % exc)
        env = self.with_context(active_test=False, lang='en_US').env
        products = {p.id:p for p in env['product.product'].browse(ids).exists()}
        departments = defaultdict(list); systems = defaultdict(list); brands = defaultdict(list)
        for d in env['division.master'].search([]): departments[norm(d.name)].append(d)
        for s in env['system.master'].search([]): systems[norm(s.name)].append(s)
        for b in env['inventory.product.brand'].search([]): brands[norm(b.name)].append(b)
        plan = {}; report=[]; grouped=defaultdict(list); blocked=set()
        for row in rows:
            pid=int(row['product_id']); p=products.get(pid)
            if not p or p.product_tmpl_id.id != int(row['template_id']) or (p.default_code or '').strip() != row['code'].strip() or not row['name'] or p.product_tmpl_id.name != row['name']:
                report.append([pid,row['code'],row['department'],row['system'],row['brand'],'Identity mismatch or missing product'])
                if p: blocked.add(p.product_tmpl_id.id)
                continue
            grouped[p.product_tmpl_id.id].append(row)
        for tid, group in sorted(grouped.items()):
            t=env['product.template'].browse(tid); r=group[0]; issues=[]; vals={}
            if tid in blocked or len({tuple(norm(g[k]) for k in ('department','system','brand')) for g in group}) != 1:
                issues.append('Template identity/classification conflict')
            else:
                dep=DEPTS.get(norm(r['department']),r['department']); sys=SYSTEMS.get(norm(r['system']),r['system'])
                ds=departments[norm(dep)]; ss=systems[norm(sys)]
                target_dep=t.department_id or (ds[0] if len(ds)==1 else False)
                if r['department'] and not t.department_id:
                    if target_dep: vals['department_id']=target_dep.id
                    else: issues.append('Department unmapped')
                if r['system'] and not t.system_id:
                    matches=[s for s in ss if target_dep and s.division==target_dep]
                    if len(matches)==1: vals['system_id']=matches[0].id
                    else: issues.append('System unmapped or department conflict')
                if t.system_id and target_dep != t.system_id.division:
                    vals.pop('department_id',None); vals.pop('system_id',None); issues.append('Existing system conflict')
                brand=r['brand'].strip()
                if brand and not t.brand_id and not norm(brand).startswith('all /') and norm(brand)!='all':
                    bs=brands[norm(brand)]
                    if len(bs)==1 and bs[0].active: vals['brand_id']=bs[0].id
                    elif not bs: vals['new_brand']=brand
                    else: issues.append('Brand ambiguous or archived')
                if vals: plan[tid]=vals
            for g in group:
                report.append([g['product_id'],g['code'],g['department'],g['system'],g['brand'],('; '.join(issues) or 'Mapped') + ('; proposed '+str(vals) if vals else '; no changes')])
        token=hashlib.sha256(raw+repr(plan).encode()+repr(report).encode()).hexdigest()
        if apply:
            if self.preview_token != token:
                raise UserError(_('Data or mappings changed. Generate a new preview before applying.'))
            for tid, proposed in plan.items():
                t=env['product.template'].browse(tid); vals=dict(proposed)
                brand=vals.pop('new_brand',None)
                if brand:
                    bs=brands[norm(brand)]
                    if not bs:
                        bs.append(env['inventory.product.brand'].create({'name':brand}))
                    vals['brand_id']=bs[0].id
                # Never replace populated fields.
                vals={k:v for k,v in vals.items() if not t[k]}
                if vals: t.write(vals)
        out=io.StringIO(); writer=csv.writer(out)
        writer.writerow(['Product ID','Code','Legacy Department','Legacy System','Legacy Brand','Result'])
        for line in report:
            writer.writerow([("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for v in line])
        self.write({'preview_token':False if apply else token,'summary':('%s: %s source variants; %s product templates with %s changes. Review CSV for all exceptions.' % ('Applied' if apply else 'Preview',len(rows),len(plan),'proposed' if not apply else 'eligible')),'result':base64.b64encode(out.getvalue().encode('utf-8-sig')),'result_name':'classification_applied.csv' if apply else 'classification_preview.csv'})
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'view_mode':'form','target':'new'}

    def action_preview(self): return self._run()
    def action_apply(self): return self._run(apply=True)
