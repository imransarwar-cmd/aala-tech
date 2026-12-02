from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .extension import _header_account

class CostSummary(models.TransientModel):
    _name = 'dvz.delivery.cost.summary'
    _description = 'Analytic Project Cost Summary'
    company_id = fields.Many2one('res.company', required=True, default=lambda s:s.env.company)
    account_id = fields.Many2one('account.analytic.account', required=True, string='Analytic Account')
    currency_id = fields.Many2one(related='company_id.currency_id')
    project_value = fields.Monetary(readonly=True)
    direct_cost = fields.Monetary(readonly=True)
    indirect_cost = fields.Monetary(readonly=True)
    total_cost = fields.Monetary(readonly=True)
    profit = fields.Monetary(readonly=True)
    margin = fields.Float(readonly=True)
    line_ids = fields.One2many('dvz.delivery.cost.summary.line','wizard_id',readonly=True)
    note = fields.Text(readonly=True)

    def action_refresh(self):
        self.ensure_one()
        if self.company_id not in self.env.companies or (self.account_id.company_id and self.account_id.company_id != self.company_id):
            raise UserError(_('Select an analytic account in an allowed company.'))
        orders = self.env['sale.order'].search([('company_id','=',self.company_id.id),('state','=','sale')]).filtered(lambda o:_header_account(o)==self.account_id)
        value = sum(o.currency_id._convert(o.amount_untaxed,self.currency_id,self.company_id,fields.Date.to_date(o.date_order)) for o in orders)
        lines = self.env['account.analytic.line'].search([('account_id','=',self.account_id.id),('company_id','=',self.company_id.id)])
        rows=[]; direct=indirect=0; skipped=0
        for line in lines:
            ml = line.move_line_id if 'move_line_id' in line._fields else False
            if not ml or ml.move_id.state != 'posted' or ml.account_id.account_type not in ('expense','expense_direct_cost','expense_depreciation'):
                skipped+=1
                continue
            move=ml.move_id
            purchase=ml.purchase_line_id.order_id if 'purchase_line_id' in ml._fields and ml.purchase_line_id else False
            is_direct=bool(purchase) or ml.account_id.account_type=='expense_direct_cost'
            amount=-line.amount
            if is_direct: direct+=amount
            else: indirect+=amount
            rows.append(fields.Command.create(dict(date=line.date,description=line.name,category='direct' if is_direct else 'indirect',partner_id=move.partner_id.id, purchase_id=purchase.id if purchase else False, move_id=move.id, analytic_line_id=line.id, amount=amount,payment_status=move.payment_state if move.move_type in ('in_invoice','in_refund') else '')))
        self.write(dict(line_ids=[fields.Command.clear()]+rows,project_value=value,direct_cost=direct,indirect_cost=indirect,total_cost=direct+indirect,profit=value-direct-indirect,margin=(value-direct-indirect)/value*100 if value else 0,note=_('Posted expense-account analytic allocations only. %s other analytic entries excluded. PO commitments, unallocated inventory valuation and non-accounting timesheets are not included. Project value is confirmed SO value, not recognized revenue.')%skipped))
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'view_mode':'form','target':'current'}

class CostSummaryLine(models.TransientModel):
    _name='dvz.delivery.cost.summary.line'
    _description='Analytic Cost Detail'
    wizard_id=fields.Many2one('dvz.delivery.cost.summary',required=True,ondelete='cascade')
    currency_id=fields.Many2one(related='wizard_id.currency_id')
    date=fields.Date()
    description=fields.Char()
    category=fields.Selection([('direct','Direct Cost'),('indirect','Indirect Cost')])
    partner_id=fields.Many2one('res.partner')
    purchase_id=fields.Many2one('purchase.order')
    move_id=fields.Many2one('account.move')
    analytic_line_id=fields.Many2one('account.analytic.line')
    amount=fields.Monetary()
    payment_status=fields.Char()

class SaleOrder(models.Model):
    _inherit='sale.order'
    def action_dvz_actual_cost_summary(self):
        self.ensure_one()
        account=_header_account(self)
        if not account: raise UserError(_('Select an Analytic Account under Other Info first.'))
        wizard=self.env['dvz.delivery.cost.summary'].create({'account_id':account.id,'company_id':self.company_id.id})
        return wizard.action_refresh()
