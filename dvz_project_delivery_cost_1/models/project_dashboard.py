"""Project-scoped entry points for delivery and analytic costing.

Counters and actions deliberately share their domains and run as the current
user. Opening a project never synchronizes deliveries or changes accounting.
"""

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class AnalyticProjectDashboard(models.Model):
    _inherit = 'account.analytic.account'

    dvz_dashboard_delivery_count = fields.Integer(
        string='Delivery Costing', compute='_compute_dvz_dashboard_counts',
        compute_sudo=False,
    )
    dvz_dashboard_analytic_count = fields.Integer(
        string='Analytic Transactions', compute='_compute_dvz_dashboard_counts',
        compute_sudo=False,
    )
    dvz_dashboard_can_view_delivery = fields.Boolean(
        compute='_compute_dvz_dashboard_counts', compute_sudo=False,
    )
    dvz_dashboard_can_view_analytic = fields.Boolean(
        compute='_compute_dvz_dashboard_counts', compute_sudo=False,
    )
    dvz_dashboard_can_view_costs = fields.Boolean(
        compute='_compute_dvz_dashboard_counts', compute_sudo=False,
    )

    def _dvz_dashboard_company(self):
        self.ensure_one()
        self.check_access('read')
        company_id = self.env.context.get('dvz_cost_company_id')
        company = (
            self.env['res.company'].browse(company_id).exists()
            if company_id else self.company_id or self.env.company
        )
        if len(company) != 1 or company not in self.env.companies:
            raise AccessError(_('Select a company you are allowed to access.'))
        if self.company_id and self.company_id != company:
            raise UserError(_('The project and analytic account must belong to the same company.'))
        return company

    def _dvz_dashboard_domains(self):
        self.ensure_one()
        company = self._dvz_dashboard_company()
        return {
            'delivery': [
                ('analytic_account_id', '=', self.id),
                ('company_id', '=', company.id),
            ],
            'analytic': [
                ('account_id', '=', self.id),
                ('company_id', '=', company.id),
            ],
        }

    @api.depends('company_id')
    @api.depends_context('uid', 'company', 'dvz_cost_company_id')
    def _compute_dvz_dashboard_counts(self):
        delivery_model = self.env['dvz.project.delivery.cost.line']
        analytic_model = self.env['account.analytic.line']
        can_delivery = delivery_model.has_access('read')
        can_analytic = analytic_model.has_access('read')
        can_costs = (
            can_analytic
            and self.env['account.move.line'].has_access('read')
            and self.env['dvz.delivery.cost.summary'].has_access('create')
        )
        for account in self:
            account.dvz_dashboard_delivery_count = 0
            account.dvz_dashboard_analytic_count = 0
            account.dvz_dashboard_can_view_delivery = False
            account.dvz_dashboard_can_view_analytic = False
            account.dvz_dashboard_can_view_costs = False
            if not account._origin.id:
                continue
            try:
                domains = account._dvz_dashboard_domains()
            except (AccessError, UserError):
                continue
            account.dvz_dashboard_can_view_delivery = can_delivery
            account.dvz_dashboard_can_view_analytic = can_analytic
            account.dvz_dashboard_can_view_costs = can_costs
            if can_delivery:
                account.dvz_dashboard_delivery_count = delivery_model.search_count(domains['delivery'])
            if can_analytic:
                account.dvz_dashboard_analytic_count = analytic_model.search_count(domains['analytic'])

    def action_dvz_project_delivery_costs(self):
        self.ensure_one()
        domain = self._dvz_dashboard_domains()['delivery']
        self.env['dvz.project.delivery.cost.line'].check_access('read')
        action = self.env['ir.actions.act_window']._for_xml_id(
            'dvz_project_delivery_cost.delivery_action'
        )
        action.update({
            'name': _('Delivery Costing - %s') % self.display_name,
            'domain': domain,
            'context': dict(
                self.env.context, create=False, edit=False, delete=False,
                default_analytic_account_id=self.id,
                search_default_group_analytic=0,
            ),
            'target': 'current',
        })
        return action

    def action_dvz_project_analytic_entries(self):
        self.ensure_one()
        domain = self._dvz_dashboard_domains()['analytic']
        self.env['account.analytic.line'].check_access('read')
        return {
            'type': 'ir.actions.act_window',
            'name': _('Analytic Transactions - %s') % self.display_name,
            'res_model': 'account.analytic.line',
            'view_mode': 'list,form,pivot',
            'domain': domain,
            'context': dict(self.env.context, create=False, edit=False, delete=False),
            'target': 'current',
        }

    def action_dvz_project_cost_dashboard(self):
        self.ensure_one()
        company = self._dvz_dashboard_company()
        summary_model = self.env['dvz.delivery.cost.summary'].with_company(company)
        summary_model.check_access('create')
        self.env['account.analytic.line'].check_access('read')
        self.env['account.move.line'].check_access('read')
        summary = summary_model.create({
            'account_id': self.id,
            'company_id': company.id,
            'sale_order_id': False,
            'so_products_only': False,
        })
        return summary.action_refresh()


class ProjectCostDashboard(models.Model):
    _inherit = 'project.project'

    dvz_dashboard_delivery_count = fields.Integer(
        string='Delivery Costing', compute='_compute_dvz_dashboard_counts',
        compute_sudo=False,
    )
    dvz_dashboard_analytic_count = fields.Integer(
        string='Analytic Transactions', compute='_compute_dvz_dashboard_counts',
        compute_sudo=False,
    )
    dvz_dashboard_can_view_delivery = fields.Boolean(
        compute='_compute_dvz_dashboard_counts', compute_sudo=False,
    )
    dvz_dashboard_can_view_analytic = fields.Boolean(
        compute='_compute_dvz_dashboard_counts', compute_sudo=False,
    )
    dvz_dashboard_can_view_costs = fields.Boolean(
        compute='_compute_dvz_dashboard_counts', compute_sudo=False,
    )

    def _dvz_dashboard_account(self):
        self.ensure_one()
        self.check_access('read')
        if not self.account_id:
            raise UserError(_('Link an Analytic Account to this project before opening costing.'))
        self.account_id.check_access('read')
        company = self.company_id or self.account_id.company_id or self.env.company
        account = self.account_id.with_context(dvz_cost_company_id=company.id)
        account._dvz_dashboard_company()
        return account

    @api.depends('account_id', 'company_id')
    @api.depends_context('uid', 'company')
    def _compute_dvz_dashboard_counts(self):
        for project in self:
            project.dvz_dashboard_delivery_count = 0
            project.dvz_dashboard_analytic_count = 0
            project.dvz_dashboard_can_view_delivery = False
            project.dvz_dashboard_can_view_analytic = False
            project.dvz_dashboard_can_view_costs = False
            if not project.account_id:
                continue
            try:
                account = project._dvz_dashboard_account()
            except (AccessError, UserError):
                continue
            project.dvz_dashboard_delivery_count = account.dvz_dashboard_delivery_count
            project.dvz_dashboard_analytic_count = account.dvz_dashboard_analytic_count
            project.dvz_dashboard_can_view_delivery = account.dvz_dashboard_can_view_delivery
            project.dvz_dashboard_can_view_analytic = account.dvz_dashboard_can_view_analytic
            project.dvz_dashboard_can_view_costs = account.dvz_dashboard_can_view_costs

    def action_dvz_project_delivery_costs(self):
        return self._dvz_dashboard_account().action_dvz_project_delivery_costs()

    def action_dvz_project_analytic_entries(self):
        return self._dvz_dashboard_account().action_dvz_project_analytic_entries()

    def action_dvz_project_cost_dashboard(self):
        return self._dvz_dashboard_account().action_dvz_project_cost_dashboard()
