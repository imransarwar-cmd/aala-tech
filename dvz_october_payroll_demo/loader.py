import json
import logging
_logger = logging.getLogger(__name__)
from calendar import monthrange
from pathlib import Path
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from odoo import models, fields, Command
from odoo.exceptions import UserError

YEAR, MONTH = 2026, 10
START = date(YEAR, MONTH, 1)
END = date(YEAR, MONTH, monthrange(YEAR, MONTH)[1])
POST = END
ATTENDANCE_SOURCE_START = date(2026, 9, 26)
PREFIX='OCT26 PAYROLL DEMO'

class PayrollImport(models.TransientModel):
    _name='dvz.october.payroll.import'
    _description='October payroll staging import'
    confirm=fields.Boolean(string='I confirm this is a staging database')
    allow_current_version=fields.Boolean(string="Allow current employment version for historical demo (staging only)", default=True)
    def run(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system') or not self.confirm:
            raise UserError('Administrator and staging confirmation required.')
        load(self.env, allow_current_version=self.allow_current_version)
        return {'type':'ir.actions.act_window','res_model':'hr.payslip','view_mode':'list,form','domain':[('name','=like',PREFIX+'%')]}

def post_init_hook(env):
    # Explicit opt-in only; installation cannot safely infer a staging database.
    if env['ir.config_parameter'].sudo().get_param('dvz_october_payroll_demo.auto_load')=='yes':
        load(env)

def employment_record(env, emp, allow_current_version=False):
    slip = env['hr.payslip']
    candidates = []
    for name, field in slip._fields.items():
        if field.type == 'many2one' and field.comodel_name in ('hr.version', 'hr.contract') and field.comodel_name in env.registry.models:
            candidates.append((name, field.comodel_name))
    candidates.sort(key=lambda pair: (pair[1] != 'hr.version', pair[0] not in ('version_id', 'contract_id')))
    if not candidates:
        raise UserError('Installed payroll has no supported employment relation on hr.payslip. Ask administrator to inspect payroll model fields.')
    name, model = candidates[0]
    records = env[model].with_context(active_test=False)
    f = records._fields
    if 'employee_id' not in f:
        raise UserError('Unsupported employment model: ' + model)
    if model == 'hr.version':
        start, end = 'contract_date_start', 'contract_date_end'
    else:
        start, end = 'date_start', 'date_end'
    if start not in f or end not in f:
        raise UserError('Employment date fields not supported on ' + model)
    domain = [('employee_id', '=', emp.id), (start, '<=', START), '|', (end, '=', False), (end, '>=', END)]
    if 'company_id' in f:
        domain.append(('company_id', '=', emp.company_id.id))
    if model == 'hr.version' and 'date_version' in f:
        matches = records.search(domain + [('date_version', '<=', START)], order='date_version desc, id desc', limit=2)
        if len(matches) > 1 and matches[0].date_version == matches[1].date_version:
            raise UserError('Ambiguous employment versions: ' + emp.name)
        record = matches[:1]
        if record and records.search_count([('employee_id', '=', emp.id), ('date_version', '>', START), ('date_version', '<=', END)]):
            raise UserError('Employment version changes during payroll period: ' + emp.name + '. Review manually.')
        if not record and allow_current_version:
            # Historical demo only: prefer a version with covering contract dates,
            # even if its effective version date was created during migration.
            record = records.search(domain, order='date_version desc, id desc', limit=1)
            if not record:
                # Current version may have no historical contract dates at all.
                # Never alter the employee or invent a historical contract.
                current = emp.version_id if 'version_id' in emp._fields else records.browse()
                if current and current._name == model and current.employee_id == emp and ('company_id' not in f or current.company_id == emp.company_id):
                    record = current
                else:
                    fallback_domain = [('employee_id', '=', emp.id), ('date_version', '<=', fields.Date.context_today(emp))]
                    if 'company_id' in f:
                        fallback_domain.append(('company_id', '=', emp.company_id.id))
                    record = records.with_context(active_test=True).search(fallback_domain, order='date_version desc, id desc', limit=1)
            if record:
                _logger.warning('October staging demo: %s uses employment version %s dated %s; historical coverage not established', emp.name, record.id, record.date_version)
                return record, name
    else:
        record = records.search(domain, limit=2)
    if len(record) != 1:
        raise UserError('No unique employment record for %s (%s). For staging only, enable current-version fallback; if no employee version exists, configure employment first.' % (emp.name, model))
    return record, name

def load(env, allow_current_version=False):
    c=env.company
    e=env['res.company'].sudo().with_company(c).with_context(allowed_company_ids=[c.id],tracking_disable=True).env
    e.cr.execute('SELECT id FROM res_company WHERE id=%s FOR UPDATE',[c.id])
    rows=json.loads(Path(__file__).with_name('source.json').read_text())
    if e['hr.payslip'].search_count([('company_id','=',c.id),('name','=like',PREFIX+'%')]):
        raise UserError('Demo already loaded.')
    if c.currency_id.name not in ('PKR','SAR'):
        raise UserError('Only PKR or SAR company currency supported.')
    employees=[]
    for r in rows:
        emp=e['hr.employee'].search([('company_id','=',c.id),('name','=ilike',r['name'])])
        if len(emp)!=1: raise UserError('Expected one existing employee: '+r['name'])
        if emp.barcode and emp.barcode!=r['code']: raise UserError('Employee ID mismatch: '+r['name'])
        contract, employment_field = employment_record(e, emp, allow_current_version)
        if e['hr.payslip'].search_count([('employee_id','=',emp.id),('date_from','<=',END),('date_to','>=',START),('state','!=','cancel')]): raise UserError('Overlapping payslip: '+r['name'])
        employees.append((emp,contract,employment_field))
    # Dedicated fixed-value salary structure; does not change existing structures or contracts.
    cat=e['hr.salary.rule.category'].create({'name':PREFIX,'code':'OCT26DEMO'})
    structure=e['hr.payroll.structure'].create({'name':PREFIX,'code':'OCT26DEMO','company_id':c.id})
    journal=e['account.journal'].search([('company_id','=',c.id),('type','=','general')],limit=1)
    if not journal: raise UserError('Configure miscellaneous journal first.')
    def account(code,name,kind,rec=False):
        m=e['account.account']; domain=[('company_ids','in',[c.id]),('code','=',code)]
        if m.search_count(domain): raise UserError('Demo account code exists: '+code)
        return m.create({'code':code,'name':PREFIX+' '+name,'account_type':kind,'reconcile':rec,'company_ids':[Command.link(c.id)]})
    cost=account('987611','Salary expense','expense'); pay=account('987612','Salary payable','liability_payable',True); tax=account('987613','Tax payable','liability_current',True); pf=account('987614','PF payable','liability_current',True); equity=account('987615','Opening equity','equity'); clearing=account('987616','Simulated clearing','asset_current')
    for r,(emp,contract,employment_field) in zip(rows,employees):
        factor=1 if c.currency_id.name=='PKR' else 1/r['rate']
        money=lambda v:c.currency_id.round(v*factor)
        parts=[('GROSS',r['gross']),('PF',r['pf']),('TAX',r['tax']),('ARREARS',r['arrears']),('LEAVE',r['leave']),('FUEL',r['fuel']),('CASH',r['cash']),('ADVANCE',r['advance']),('INCENTIVE',r['incentive'])]
        parts.append(('SOURCE_ADJUSTMENT',r['net']-sum(v for k,v in parts)))
        vals=[(k,money(v)) for k,v in parts]; net=money(r['net']); vals.append(('ROUNDING',net-sum(v for k,v in vals)))
        # Per-employee structure with fixed rules, so compute_sheet reproduces source values.
        st=structure.copy({'name':PREFIX+' '+r['code'],'code':'OCT26'+r['code'],'rule_ids':[Command.clear()]})
        rules=e['hr.salary.rule']
        for seq,(key,amount) in enumerate(vals+[('NET',net)],1):
            rule=rules.create({'name':key,'code':key,'sequence':seq*10,'category_id':cat.id,'condition_select':'none','amount_select':'fix','amount_fix':amount})
            st.write({'rule_ids':[Command.link(rule.id)]})
        for j,status in enumerate(r['attendance']):
            if status not in ('P','WFH'): continue
            day=ATTENDANCE_SOURCE_START+timedelta(days=j)
            if not START <= day <= END: continue
            ci=datetime.combine(day,time(9),tzinfo=ZoneInfo('Asia/Karachi')).astimezone(timezone.utc).replace(tzinfo=None); co=ci+timedelta(hours=8)
            if e['hr.attendance'].search_count([('employee_id','=',emp.id),('check_in','<',co),'|',('check_out','=',False),('check_out','>',ci)]): raise UserError('Overlapping attendance: '+r['name']+' '+str(day))
            e['hr.attendance'].create({'employee_id':emp.id,'check_in':ci,'check_out':co})
        slip=e['hr.payslip'].create({'name':PREFIX+' '+r['name'],'employee_id':emp.id,employment_field:contract.id,'struct_id':st.id,'date_from':START,'date_to':END,'company_id':c.id})
        # Some Odoo 19 payroll forks recompute the structure from the employee version.
        # Keep the dedicated import structure; do not change the employment record.
        slip.write({'struct_id': st.id})
        slip.compute_sheet()
        def net_total():
            return sum(slip.line_ids.filtered(lambda l: l.code == 'NET').mapped('total'))
        if c.currency_id.compare_amounts(net_total(), net) != 0:
            # Explicit source-based draft lines for this staging-only import.
            # This is not a native statutory payroll calculation.
            _logger.warning('October demo: native net %s differs from source %s for %s; loading fixed source lines', net_total(), net, emp.name)
            slip.write({'struct_id': st.id})
            line_model = e['hr.payslip.line']
            commands = [Command.clear()]
            for seq, (key, amount) in enumerate(vals + [('NET', net)], 1):
                rule = st.rule_ids.filtered(lambda x: x.code == key)
                if len(rule) != 1:
                    raise UserError('Expected one import salary rule: ' + key)
                data = {'salary_rule_id': rule.id, 'name': key, 'code': key,
                        'category_id': cat.id, 'sequence': seq * 10,
                        'amount': amount, 'quantity': 1.0, 'rate': 100.0,
                        'employee_id': emp.id}
                for field_name, field in line_model._fields.items():
                    if field.type == 'many2one' and field.comodel_name == contract._name and field_name in ('contract_id', 'version_id'):
                        data[field_name] = contract.id
                commands.append(Command.create({k:v for k,v in data.items() if k in line_model._fields}))
            slip.write({'line_ids': commands})
        actual = net_total()
        if c.currency_id.compare_amounts(actual, net) != 0:
            raise UserError('Payslip net mismatch for %s: expected %s, calculated %s %s. Rules: %s' % (r['name'], net, actual, c.currency_id.name, ', '.join(slip.line_ids.mapped('code'))))
        # Draft payslip retained; separate simulated accounting avoids double posting native payroll.
        partner=emp.work_contact_id
        if not partner: raise UserError('Missing employee work contact: '+r['name'])
        def line(a,v): return {'name':PREFIX+' '+r['name'],'account_id':a.id,'partner_id':partner.id,'debit':max(v,0),'credit':max(-v,0)}
        def move(label,day,items):
            m=e['account.move'].create({'journal_id':journal.id,'company_id':c.id,'date':day,'ref':PREFIX+' '+label+' '+r['code'],'line_ids':[Command.create(line(a,v)) for a,v in items if v]}); m.action_post(); return m.line_ids
        old=money(r['net']*.05); paid=money(r['net']*.9); t=money(-r['tax']); p=money(-r['pf']); tp=money(-r['tax']*.8)
        opening=move('SIM opening',START-timedelta(days=1),[(equity,old),(pay,-old)])
        accrual=move('SIM accrual',POST,[(cost,net+t+p),(pay,-net),(tax,-t),(pf,-p)])
        payment=move('SIM salary payment',POST,[(pay,paid),(clearing,-paid)])
        (opening|accrual|payment).filtered(lambda l:l.account_id==pay).reconcile()
        if tp:
            taxpayment=move('SIM tax payment',POST,[(tax,tp),(clearing,-tp)])
            (accrual|taxpayment).filtered(lambda l:l.account_id==tax).reconcile()
