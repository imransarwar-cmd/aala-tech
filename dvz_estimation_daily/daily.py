from datetime import timedelta
from odoo import api, fields, models
from odoo.exceptions import ValidationError, AccessError
from odoo.addons.dvz_estimation_base.rfq import STAGES, riyadh

class History(models.Model):
    _name = 'dvz.estimation.history'
    _description = 'Estimation daily history'
    _order = 'id desc'
    _rec_name = 'rfq_id'

    rfq_id = fields.Many2one('dvz.estimation.rfq',required=True,index=True,ondelete='restrict')
    author_id = fields.Many2one('res.users',required=True)
    day = fields.Date(required=True,index=True)
    stage = fields.Selection(STAGES,required=True)
    forecast = fields.Date(required=True)
    remaining = fields.Float(string='Hours left')
    note = fields.Text(required=True)
    confirmed = fields.Boolean(string='Price and handover confirmed')

class RFQ(models.Model):
    _inherit = 'dvz.estimation.rfq'
    history_ids = fields.One2many('dvz.estimation.history','rfq_id',readonly=True)
    last_day = fields.Date(string='Last update',readonly=True,copy=False)
    remaining = fields.Float(string='Hours left',readonly=True,copy=False)
    next_day = fields.Boolean(compute='_next_day')

    def _next_day(self):
        day = working_day(self)
        for r in self:
            r.next_day = r.stage != '100' and r.forecast == day

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.update(last_day=False,remaining=0,history_ids=[])
        return super().create(vals_list)

    def write(self, vals):
        if {'last_day','remaining','history_ids'} & vals.keys():
            raise AccessError('Use Daily Update.')
        if 'owner_id' in vals and any(r.owner_id.id != vals['owner_id'] for r in self):
            vals = dict(vals,last_day=False)
        return super().write(vals)

    def action_update(self):
        self.ensure_one()
        self.check_access('read')
        if self.owner_id != self.env.user and not (self._manager() and self.stage == '90'):
            raise AccessError('Only the assigned estimator or the reviewing manager can update.')
        return dict(type='ir.actions.act_window',name='Daily Update',target='new',
                    res_model='dvz.estimation.update',view_mode='form',views=[(False,'form')],
                    context=dict(default_rfq_id=self.id,default_stage=self.stage,
                                 default_forecast=self.forecast,default_remaining=self.remaining,
                                 default_seen=self.history_ids[:1].id or 0))

    @api.model
    def overview(self):
        today = riyadh(self)
        opened = [('stage','!=','100')]
        filters = [('Open RFQs',[]),('Overdue',[('due_date','<',today)]),
                   ('Due today',[('due_date','=',today)]),
                   ('Next working day',[('forecast','=',working_day(self))]),
                   ('Pending review',[('stage','=','90')]),('Unassigned',[('owner_id','=',False)]),
                   ('No update today',[('owner_id','!=',False),'|',('last_day','=',False),('last_day','<',today)])]
        cards = [dict(label=label,count=self.search_count(opened+domain),domain=opened+domain)
                 for label,domain in filters]
        teams = [dict(label=dept.display_name,count=count,domain=opened+[('department_id','=',dept.id)])
                 for dept,count in self._read_group(opened,['department_id'],['__count'])]
        return dict(manager=self._manager(), can_register=self._can_register(),
                    ready=bool(self.env['dvz.estimation.team'].search_count(self._team_domain())),
                    company=self.env.company.display_name, cards=cards,teams=sorted(teams,key=lambda t:-t['count']))

def working_day(record):
    day = riyadh(record) + timedelta(days=1)
    while day.weekday() in (4,5):
        day += timedelta(days=1)
    return day

def validate_step(old,new,owner,manager,confirmed):
    if old == '100':
        raise ValidationError('Closed RFQs are locked.')
    if old == '90' and new in ('75','95'):
        if owner or not manager:
            raise AccessError('An independent Estimation Manager must review.')
    elif not owner:
        raise AccessError('Only the assigned estimator can submit this update.')
    elif new == '100':
        if old != '95' or not confirmed:
            raise ValidationError('Complete review and confirm verified pricing and delivery first.')
    elif (new == '95' and old != '95') or (old in ('90','95') and old != new):
        raise ValidationError('Use the review workflow.')

class Update(models.TransientModel):
    _name = 'dvz.estimation.update'
    _description = 'Record an estimation update'

    rfq_id = fields.Many2one('dvz.estimation.rfq',required=True,readonly=True)
    seen = fields.Integer(readonly=True)
    stage = fields.Selection(STAGES,required=True)
    forecast = fields.Date(required=True)
    remaining = fields.Float(string='Hours left',required=True)
    note = fields.Text(required=True)
    confirmed = fields.Boolean(string='I verified the approved price and sent the quotation to Sales')

    def action_save(self):
        self.ensure_one()
        self.check_access('read')
        r = self.rfq_id
        r.ensure_one()
        r.check_access('read')
        self.env.cr.execute('SELECT id FROM dvz_estimation_rfq WHERE id=%s FOR UPDATE',[r.id])
        r.invalidate_recordset()
        r.check_access('read')
        if (r.history_ids[:1].id or 0) != self.seen:
            raise ValidationError('Another update was saved. Refresh the RFQ first.')
        owner = r.owner_id == self.env.user
        validate_step(r.stage,self.stage,owner,r._manager(),self.confirmed)
        if not (self.note or "").strip() or self.remaining < 0 or self.forecast < r.inquiry_date:
            raise ValidationError('Enter a note, nonnegative hours and a valid forecast.')
        if not owner and (self.forecast != r.forecast or self.remaining != r.remaining):
            raise ValidationError('A reviewer may only change the decision and note.')
        day = riyadh(self)
        hours = 0 if self.stage == '100' else self.remaining
        # The actor and target are verified above. Only fixed fields are elevated.
        vals = dict(stage=self.stage,forecast=self.forecast,remaining=hours)
        self.env['dvz.estimation.history'].sudo().with_context({}).create(dict(vals,rfq_id=r.id,day=day,
            author_id=self.env.uid,note=self.note.strip(),confirmed=self.stage=='100'))
        if owner:
            vals['last_day'] = day
        r.sudo()._save_progress(vals)
        return {'type':'ir.actions.act_window_close'}
