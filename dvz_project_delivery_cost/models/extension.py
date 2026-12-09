from collections import Counter
import logging

from odoo import fields, models, _
from odoo.exceptions import AccessError
from .delivery_costing_policy import get_delivery_costing_policy
from .analytic_account import _distribution_account_ids

_logger = logging.getLogger(__name__)


def _delivery_order_and_line(move):
    """Identify SO deliveries through the line or an explicit picking/group link."""
    line = move.sale_line_id
    if line:
        return line.order_id, line
    picking = move.picking_id
    if picking and 'sale_id' in picking._fields and picking.sale_id:
        return picking.sale_id, False
    group = move.group_id
    if group and 'sale_id' in group._fields and group.sale_id:
        return group.sale_id, False
    return False, False


def _header_account(order):
    for name in ('analytic_account_id', 'account_analytic_id', 'analytic_id', 'project_analytic_account_id'):
        field = order._fields.get(name)
        if field and field.type == 'many2one' and field.comodel_name == 'account.analytic.account' and order[name]:
            return order[name]
    return order.env['account.analytic.account']


class Analytic(models.Model):
    _inherit = 'account.analytic.account'

    def _dvz_sync_delivery_cost_moves(self, moves):
        # Base stock validation also calls this method. Keep one common engine.
        return self.env['dvz.delivery.sync']._dvz_sync_line_analytics(moves, account_ids=set(self.ids))

    def _dvz_sync_all_delivery_costs(self):
        for company in self.env.companies:
            moves = self.env['stock.move'].sudo().with_company(company).search([
                ('company_id', '=', company.id), ('state', '=', 'done'),
                ('location_dest_id.usage', '=', 'customer'), ('picking_id', '!=', False),
            ])
            self.env['dvz.delivery.sync']._dvz_sync_line_analytics(moves, account_ids=set(self.ids))


class DeliverySync(models.AbstractModel):
    _name = 'dvz.delivery.sync'
    _description = 'Read-only delivery synchronization service'

    def _dvz_sync_line_analytics(self, moves, account_ids=None):
        stats = Counter()
        scope, selected = get_delivery_costing_policy(self.env)
        Account = self.env['account.analytic.account'].sudo().with_context(active_test=False)
        Cost = self.env['dvz.project.delivery.cost.line'].sudo()
        for move in moves:
            stats['scanned'] += 1
            if move.state != 'done' or move.location_dest_id.usage != 'customer' or not move.picking_id:
                stats['not_completed_customer'] += 1
                continue
            order, line = _delivery_order_and_line(move)
            if not order:
                stats['no_sale_line'] += 1
                continue
            if order.company_id != move.company_id or (line and line.company_id != move.company_id):
                stats['company_mismatch'] += 1
                continue
            header = _header_account(order)
            ids = {header.id} if header else (_distribution_account_ids(line.analytic_distribution) if line else set())
            if not ids and not line:
                # Only an unambiguous product-level project link is acceptable.
                candidates = order.order_line.filtered(
                    lambda r: r.product_id == move.product_id and not r.display_type)
                candidates_ids = {account_id for candidate in candidates
                                  for account_id in _distribution_account_ids(candidate.analytic_distribution)}
                if len(candidates_ids) == 1:
                    ids = candidates_ids
            if not ids:
                stats['no_analytic'] += 1
                continue
            if scope == 'none':
                stats['disabled'] += 1
                continue
            if scope == 'selected':
                ids &= selected
            if account_ids is not None:
                ids &= account_ids
            accounts = Account.browse(sorted(ids)).exists().filtered(lambda a: not a.company_id or a.company_id == move.company_id)
            if not accounts:
                stats['no_enabled_account'] += 1
                continue
            qty = move.quantity if 'quantity' in move._fields else move.quantity_done
            if qty <= 0:
                stats['zero_qty'] += 1
                continue
            company = move.company_id
            currency = company.currency_id
            sale_uom = (line.product_uom_id if 'product_uom_id' in line._fields
                        else line.product_uom) if line else move.product_uom
            if move.product_uom != sale_uom:
                qty = move.product_uom._compute_quantity(qty, sale_uom)
            date = move.picking_id.date_done or move.date
            # Delivery-only additions have no SO price: show quantity, never invent a value.
            price = (order.currency_id._convert(line.price_unit, currency, company,
                     fields.Date.to_date(date), round=False) if line else 0.0)
            for account in accounts:
                vals = dict(analytic_account_id=account.id, stock_move_id=move.id,
                    picking_id=move.picking_id.id, sale_order_id=order.id,
                    sale_line_id=line.id if line else False, product_id=move.product_id.id,
                    product_uom_id=sale_uom.id, delivered_qty=qty, analytic_percent=100,
                    unit_cost=price, amount=currency.round(qty * price), currency_id=currency.id,
                    company_id=company.id, delivery_date=date)
                # Serialize competing syncs of the same move/account.
                self.env.cr.execute('SELECT pg_advisory_xact_lock(%s, %s)', (move.id, account.id))
                existing = Cost.search([('stock_move_id','=',move.id), ('analytic_account_id','=',account.id)], limit=1)
                if existing:
                    existing.write(vals)
                    stats['updated'] += 1
                else:
                    Cost.create(vals)
                    stats['created'] += 1
        return stats


def _summary(stats):
    return _('Moves scanned: %(scanned)s; created: %(created)s; updated: %(updated)s; no sales line: %(no_sale_line)s; no header account or line distribution: %(no_analytic)s; no enabled account: %(no_enabled_account)s; disabled: %(disabled)s; zero quantity: %(zero_qty)s; company mismatch: %(company_mismatch)s; not completed customer move: %(not_completed_customer)s', **{k: stats[k] for k in ('scanned','created','updated','removed','no_sale_line','no_analytic','no_enabled_account','disabled','zero_qty','company_mismatch','not_completed_customer')})


class SaleOrder(models.Model):
    _inherit = 'sale.order'
    dvz_delivery_line_count = fields.Integer(compute='_compute_dvz_delivery_line_count')

    def _compute_dvz_delivery_line_count(self):
        for order in self:
            order.dvz_delivery_line_count = self.env['dvz.project.delivery.cost.line'].search_count([('sale_order_id','=',order.id)])

    def action_dvz_sale_delivery_cost(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('dvz_project_delivery_cost.delivery_action')
        action.update(domain=[('sale_order_id','=',self.id)], context={'create':False,'search_default_group_analytic':1})
        return action

    def action_dvz_order_analytic_entries(self):
        self.ensure_one()
        account = _header_account(self)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Analytic Transactions'),
            'res_model': 'account.analytic.line',
            'view_mode': 'list,form,pivot',
            'domain': [('account_id', '=', account.id), ('company_id', '=', self.company_id.id)] if account else [('id', '=', False)],
            'context': {'create': False, 'edit': False, 'delete': False},
        }

    def action_dvz_sync_order_delivery(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only administrators can synchronize delivery costing.'))
        moves = self.env['stock.move'].sudo().search([
            ('company_id','=',self.company_id.id), ('state','=','done'),
            ('location_dest_id.usage','=','customer'), '|',
            ('sale_line_id.order_id','=',self.id), ('picking_id','in',self.picking_ids.ids)])
        stats = self.env['dvz.delivery.sync']._dvz_sync_line_analytics(
            moves.filtered(lambda m: _delivery_order_and_line(m)[0] == self))
        return _notification(stats)


def _notification(stats):
    return {'type':'ir.actions.client','tag':'display_notification','params':{'title':_('Delivery Costing'),'message':_summary(stats),'type':'success' if stats['created'] or stats['updated'] else 'warning','sticky':True,'next':{'type':'ir.actions.client','tag':'reload'}}}


class Settings(models.TransientModel):
    _inherit = 'res.config.settings'

    def action_dvz_backfill_delivery(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only administrators can synchronize delivery costing.'))
        moves = self.env['stock.move'].sudo().search([
            ('company_id','=',self.env.company.id), ('state','=','done'),
            ('location_dest_id.usage','=','customer'), ('picking_id','!=',False)])
        return _notification(self.env['dvz.delivery.sync']._dvz_sync_line_analytics(moves))


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, *args, **kwargs):
        """Synchronize completed customer deliveries without blocking stock validation."""
        done = super()._action_done(*args, **kwargs)
        eligible = done.filtered(lambda m: m.state == 'done' and m.picking_id
                                 and m.location_dest_id.usage == 'customer'
                                 and _delivery_order_and_line(m)[0])
        if eligible:
            try:
                with self.env.cr.savepoint():
                    self.env['dvz.delivery.sync']._dvz_sync_line_analytics(eligible)
            except Exception:
                _logger.exception('Delivery costing synchronization failed after stock validation')
        return done
