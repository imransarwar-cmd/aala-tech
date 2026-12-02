from odoo import api, fields, models, _
from odoo.exceptions import AccessError
from odoo.addons.dvz_project_delivery_cost.models.analytic_account import _distribution_has_account

class Analytic(models.Model):
    _inherit = 'account.analytic.account'

    def _dvz_sale_lines(self):
        self.ensure_one()
        lines = super()._dvz_sale_lines()
        company = self.company_id or self.env.company
        SaleLine = self.env['sale.order.line']
        # Explicit analytic distributions take precedence over project fallback.
        candidates = SaleLine.search([('company_id','=',company.id),('order_id.state','=','sale'),('analytic_distribution','!=',False)])
        lines |= candidates.filtered(lambda l: _distribution_has_account(l.analytic_distribution,self.id))
        Project = self.env['project.project'].with_context(active_test=False)
        for field in ('account_id','analytic_account_id'):
            if field in Project._fields and Project._fields[field].comodel_name == 'account.analytic.account':
                projects = Project.search([(field,'=',self.id)])
                for project in projects:
                    if 'sale_line_id' in project._fields and project.sale_line_id:
                        lines |= project.sale_line_id.order_id.order_line.filtered(lambda l: not l.analytic_distribution)
                    if 'sale_order_id' in project._fields and project.sale_order_id:
                        lines |= project.sale_order_id.order_line.filtered(lambda l: not l.analytic_distribution)
                break
        return lines.filtered(lambda l: l.company_id == company and not l.display_type)

class SaleOrder(models.Model):
    _inherit = 'sale.order'
    dvz_delivery_line_count = fields.Integer(compute='_compute_dvz_delivery_line_count')

    def _compute_dvz_delivery_line_count(self):
        Cost = self.env['dvz.project.delivery.cost.line']
        for order in self:
            order.dvz_delivery_line_count = Cost.search_count([('sale_order_id','=',order.id)])

    def action_dvz_sale_delivery_cost(self):
        self.ensure_one()
        return {'type':'ir.actions.act_window','name':_('Delivery Costing'),'res_model':'dvz.project.delivery.cost.line','view_mode':'list,form','domain':[('sale_order_id','=',self.id)],'context':{'create':False,'search_default_group_analytic':1}}

class Settings(models.TransientModel):
    _inherit = 'res.config.settings'

    def action_dvz_backfill_delivery(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only administrators can synchronize delivery costing.'))
        accounts = self.env['account.analytic.account'].with_context(active_test=False).search(['|',('company_id','=',False),('company_id','=',self.env.company.id)])
        accounts.invalidate_recordset(['dvz_project_delivery_costing'])
        accounts.filtered('dvz_project_delivery_costing')._dvz_sync_all_delivery_costs()
        return {'type':'ir.actions.client','tag':'display_notification','params':{'title':_('Delivery Costing'),'message':_('Historical delivery synchronization completed for the current company.'),'type':'success','sticky':False}}

class Picking(models.Model):
    _inherit = 'stock.picking'

    def _action_done(self):
        result = super()._action_done()
        for company in self.mapped('company_id'):
            moves = self.filtered(lambda p:p.company_id == company).move_ids.filtered(lambda m:m.state=='done' and m.sale_line_id and m.location_dest_id.usage=='customer')
            if not moves:
                continue
            # Stock users may not have analytic access; limit elevated sync to the delivery company.
            accounts = self.env['account.analytic.account'].sudo().with_company(company).with_context(active_test=False).search(['|',('company_id','=',False),('company_id','=',company.id)])
            for account in accounts.filtered('dvz_project_delivery_costing'):
                account._dvz_sync_delivery_cost_moves(moves)
        return result
