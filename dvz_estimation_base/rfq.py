from datetime import timedelta
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

STAGES = [('0','0% · Not started'), ('10','10% · Documents reviewed'),
          ('40','40% · Quantity takeoff'), ('60','60% · Engineering design'),
          ('75','75% · Costing completed'), ('90','90% · Under internal review'),
          ('95','95% · Review completed'), ('100','100% · Closed')]

def riyadh(record):
    return fields.Date.context_today(record.with_context(tz='Asia/Riyadh'))

class Team(models.Model):
    _name = 'dvz.estimation.team'
    _description = 'Estimation department access'
    _rec_name = 'department_id'

    @api.depends('department_id.name','company_id.name')
    def _compute_display_name(self):
        for team in self:
            team.display_name = team.department_id.name or 'New team'

    company_id = fields.Many2one('res.company', required=True, default=lambda self:self.env.company)
    department_id = fields.Many2one('dvz.product.department', required=True, ondelete='restrict')
    member_ids = fields.Many2many('res.users','dvz_est_team_member_rel','team_id','user_id',
                                  string='Estimators', domain=[('share','=',False)])
    viewer_ids = fields.Many2many('res.users','dvz_est_team_view_rel','team_id','user_id',
                                  string='Department viewers', domain=[('share','=',False)])
    _unique_department = models.Constraint('UNIQUE(company_id, department_id)', 'Use one team per department and company.')

    def write(self, vals):
        if {'company_id','department_id'} & vals.keys():
            raise ValidationError('Create a separate team for a different department or company.')
        return super().write(vals)

class RFQ(models.Model):
    _name = 'dvz.estimation.rfq'
    _description = 'Estimation RFQ'
    _order = 'due_date, id desc'
    _rec_names_search = ['name','project_name']

    name = fields.Char(string='RFQ', default='New', required=True, readonly=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self:self.env.company)
    team_id = fields.Many2one('dvz.estimation.team', required=True, ondelete='restrict', string='Department team')
    department_id = fields.Many2one(related='team_id.department_id', store=True, string='Department')
    eligible_ids = fields.Many2many(related='team_id.member_ids', string='Eligible estimators')
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, ondelete='restrict', check_company=True)
    project_name = fields.Char(required=True, string='Project')
    project_status = fields.Selection([('bid','Bidding'), ('hand','In Hand')],required=True)
    system_id = fields.Many2one('dvz.product.system',required=True,ondelete='restrict')
    brand_ids = fields.Many2many('dvz.product.brand',string='Brands')
    activity = fields.Selection([('quote','Quote'),('revision','Revised quote'),('sub','Technical submittal'),
        ('drawing','Shop drawings'),('schema','Schematics'),('other','Other')],required=True,default='quote')
    sales_id = fields.Many2one('res.users',required=True,string='Salesperson',domain=[('share','=',False)])
    owner_id = fields.Many2one('res.users',string='Presales person',index=True,ondelete='restrict')
    source = fields.Selection([('email','Email'),('wa','WhatsApp')],required=True,default='email')
    inquiry_date = fields.Date(required=True,default=riyadh)
    due_date = fields.Date(required=True,string='Customer due date')
    forecast = fields.Date(required=True,string='Expected closing')
    comments = fields.Text()
    stage = fields.Selection(STAGES,required=True,default='0',readonly=True,copy=False,index=True)
    _unique_ref = models.Constraint('UNIQUE(name)', 'RFQ reference already used.')

    @api.model
    def _manager(self):
        return self.env.su or self.env.user.has_group('dvz_estimation_base.manager')

    @api.model
    def _can_register(self):
        return self._manager() or self.env.user.has_group('dvz_estimation_base.entry')

    @api.model
    def default_get(self, field_list):
        vals = super().default_get(field_list)
        if not self._manager() and 'owner_id' in field_list:
            vals['owner_id'] = self.env.uid
        if 'team_id' in field_list and not vals.get('team_id'):
            teams = self.env['dvz.estimation.team'].search(self._team_domain(), limit=2)
            if len(teams) == 1:
                vals['team_id'] = teams.id
        return vals

    def _team_domain(self):
        domain = [('company_id','=',self.env.company.id)]
        if not self._manager():
            domain.append(('member_ids','in',[self.env.uid]))
        return domain

    entry_team_ids = fields.Many2many('dvz.estimation.team', compute='_entry_teams')
    @api.depends_context('uid','company')
    def _entry_teams(self):
        teams = self.env['dvz.estimation.team'].search(self._team_domain())
        for r in self:
            r.entry_team_ids = teams

    @api.onchange('team_id')
    def _reset_team(self):
        if not self._manager():
            self.owner_id = self.env.user
        elif self.owner_id not in self.eligible_ids:
            self.owner_id = False
        if self.system_id.department_id != self.department_id:
            self.system_id = False

    @api.model_create_multi
    def create(self, vals_list):
        if not self._can_register():
            raise AccessError('Registration requires Presales Entry or Estimation Manager.')
        for vals in vals_list:
            if not self._manager():
                if vals.get('owner_id') and vals['owner_id'] != self.env.uid:
                    raise AccessError('Only a manager can assign work to another user.')
                vals['owner_id'] = self.env.uid
            if 'eligible_ids' in vals or 'department_id' in vals:
                raise AccessError('Select a department team instead of modifying its fields.')
            vals.update(stage='0',company_id=self.env.company.id,
                        name=self.env['ir.sequence'].next_by_code('dvz.estimation.pilot'))
        records = super().create(vals_list)
        records._validate_assignment()
        return records

    def _validate_assignment(self):
        for r in self:
            if not self._manager() and (r.owner_id != self.env.user or self.env.user not in r.team_id.member_ids):
                raise AccessError('Register only against your own department team.')
            if r.team_id.company_id != r.company_id or r.team_id.department_id != r.system_id.department_id:
                raise ValidationError('Select a system belonging to the selected department and company.')
            r._check_company(['partner_id'])
            if r.owner_id and (r.owner_id not in r.eligible_ids or not r.owner_id.active or
                               r.owner_id.share or r.company_id not in r.owner_id.sudo().company_ids):
                raise ValidationError('Select an active internal estimator from this department and company.')
            if r.due_date < r.inquiry_date or r.forecast < r.inquiry_date:
                raise ValidationError('Due and expected closing dates cannot precede the inquiry.')

    def write(self, vals):
        if not self._manager() or {'name','company_id','stage','department_id','eligible_ids'} & vals.keys():
            raise AccessError('Use manager assignment or the daily update action.')
        if any(r.stage in ('90','95','100') for r in self):
            raise ValidationError('Return reviewed work to costing before editing. Closed RFQs are locked.')
        result = super().write(vals)
        self._validate_assignment()
        return result

    def action_next_day(self):
        day = riyadh(self) + timedelta(days=1)
        while day.weekday() in (4,5):
            day += timedelta(days=1)
        return {'type':'ir.actions.act_window','name':'Expected next working day',
                'res_model':self._name,'view_mode':'list,form',
                'domain':[('stage','!=','100'),('forecast','=',day)]}

    def _save_progress(self, vals):
        return super().write(vals)
