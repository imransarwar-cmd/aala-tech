from collections import defaultdict
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from .helpers import CANONICAL, normalize_search, stock_column_defaults


class Product(models.Model):
    _inherit = 'product.product'

    dvz_description = fields.Char(string='Descriptions', compute='_dvz_product_description')

    @api.depends('name', 'product_template_attribute_value_ids')
    @api.depends_context('lang')
    def _dvz_product_description(self):
        for product in self:
            variant = product.product_template_attribute_value_ids._get_combination_name()
            product.dvz_description = '%s (%s)' % (product.name, variant) if variant else product.name


    dvz_buffer_qty = fields.Float(
        string='Buffer Qty', compute='_compute_dvz_buffer', digits='Product Unit',
        help='Current sum of active reordering rule minimums. This is a planning threshold.')
    dvz_alloc_project_ids = fields.Many2many(
        'project.project', compute='_compute_dvz_parties', string='Project',
        help='Distinct projects on accessible active reservations and open manual requests.')
    dvz_alloc_customer_ids = fields.Many2many(
        'res.partner', compute='_compute_dvz_parties', string='Customer',
        help='Distinct customers on accessible active reservations and open manual requests.')

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        result = super().fields_get(allfields=allfields, attributes=attributes)
        # Two families of Many2one fields coexist. Retain old values and RPC access.
        for old, new in CANONICAL.items():
            if old in result and new in self._fields:
                meta = dict(result[old])
                if 'groupable' in meta:
                    meta['groupable'] = False
                if 'string' in meta:
                    meta['string'] = _('Legacy inventory • %s', meta['string'])
                result[old] = meta
        return result

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'search':
            normalize_search(arch)
        elif view_type == 'list':
            stock_column_defaults(arch)
        return arch, view

    def _dvz_scope(self, location_field):
        domain = [('company_id', 'in', self.env.companies.ids)]
        ctx = self.env.context
        for key, target in [('location', location_field), ('warehouse_id', location_field+'.warehouse_id')]:
            val = ctx.get(key)
            if not val:
                continue
            ids = val if isinstance(val, (tuple, list)) else [val]
            if not all(isinstance(x, int) for x in ids):
                # Do not fall back to all warehouses for an unsupported context.
                return [('id', '=', 0)]
            domain.append((target, 'child_of' if key == 'location' else 'in', list(ids)))
        return domain

    @api.depends_context('company', 'uid', 'location', 'warehouse_id')
    def _compute_dvz_buffer(self):
        totals = defaultdict(float)
        points = self.env['stock.warehouse.orderpoint']
        if self.ids and points.has_access('read'):
            domain = self._dvz_scope('location_id') + [
                ('product_id', 'in', self.ids), ('active', '=', True)]
            for point in points.search(domain):
                totals[point.product_id.id] += point.product_min_qty
        for product in self:
            product.dvz_buffer_qty = totals[product.id]

    def _dvz_move_domain(self, include_pending=False):
        domain = self._dvz_scope('location_id') + [('location_id.usage', '=', 'internal')]
        active = ['&', ('state', 'in', ['assigned', 'partially_available']),
                  ('dvz_current_reserved_qty', '>', 0)]
        if include_pending:
            domain += ['|', *active, '&', ('dvz_reserve_id', '!=', False),
                       ('state', 'in', ['confirmed', 'waiting', 'partially_available', 'assigned'])]
        else:
            domain += active
        if self.ids:
            domain.append(('product_id', 'in', self.ids))
        return domain

    @api.depends_context('company', 'uid', 'location', 'warehouse_id', 'to_date')
    def _compute_dvz_parties(self):
        projects, customers = defaultdict(set), defaultdict(set)
        if self.ids and not self.env.context.get('to_date'):
            moves = self.env['stock.move'].search(self._dvz_move_domain(include_pending=True))
            for move in moves:
                if move.dvz_project_id:
                    projects[move.product_id.id].add(move.dvz_project_id.id)
                if move.dvz_report_customer_id:
                    customers[move.product_id.id].add(move.dvz_report_customer_id.id)
        def visible(model, groups):
            records = self.env[model]
            ids = set().union(*groups.values())
            if not ids or not records.has_access('read'):
                return set()
            return set(records.search([('id','in',list(ids))]).ids)
        permitted_p = visible('project.project', projects)
        permitted_c = visible('res.partner', customers)
        for product in self:
            product.dvz_alloc_project_ids = self.env['project.project'].browse(
                sorted(projects[product.id] & permitted_p))
            product.dvz_alloc_customer_ids = self.env['res.partner'].browse(
                sorted(customers[product.id] & permitted_c))

    def _dvz_check(self):
        if not self.env.user.has_group('stock.group_stock_user'):
            raise AccessError(_('Inventory access is required.'))
        self.check_access('read')
        if self.env.context.get('to_date'):
            raise UserError(_('Return to current stock to manage reservations.'))

    def action_dvz_manual_reserve(self):
        self._dvz_check()
        self.env['dvz.reserve'].check_access('create')
        if any(not p.is_storable or (p.company_id and p.company_id != self.env.company) for p in self):
            raise UserError(_('Select stockable products in the current company.'))
        defaults = {'default_company_id': self.env.company.id,
                    'default_line_ids': [(0, 0, {'product_id': p.id, 'quantity': 1.0}) for p in self]}
        wh = self.env['dvz.reserve']._dvz_default_warehouse()
        defaults.update(default_warehouse_id=wh.id, dialog_size='large')
        return {'name': _('Manual Reserve'), 'type': 'ir.actions.act_window',
                'res_model': 'dvz.reserve', 'view_mode': 'form', 'target': 'new',
                'views': [(self.env.ref('dvz_stock_workspace.manual_popup').id,'form')],
                'context': defaults}

    def _dvz_groups(self, group):
        self._dvz_check()
        action = self.env['ir.actions.actions']._for_xml_id('dvz_stock_reserve.action_dvz_reserved_moves')
        action['domain'] = self._dvz_move_domain(include_pending=True)
        action['context'] = {'create':False, 'edit':False, 'delete':False,
                             'group_by':[group, 'product_id', 'product_uom']}
        return action

    def action_dvz_by_project(self):
        return self._dvz_groups('dvz_project_id')

    def action_dvz_by_customer(self):
        return self._dvz_groups('dvz_report_customer_id')

    @api.model
    def dvz_stock_overview(self, domain):
        """A snapshot of all accessible matches. Do not use the web pager's limit."""
        self._dvz_check()
        products = self.search(domain, order='id')
        groups = dict(products=products.ids, reserved=[], spare=[], below=[], negative=[])
        for start in range(0, len(products), 800):
            batch = products[start:start+800]
            for product in batch:
                free = product.free_qty
                if product.inventory_reserved_qty > 0:
                    groups['reserved'].append(product.id)
                if free > 0:
                    groups['spare'].append(product.id)
                if product.dvz_buffer_qty > 0 and free < product.dvz_buffer_qty:
                    groups['below'].append(product.id)
                if free < 0:
                    groups['negative'].append(product.id)
        return groups

    def action_dvz_snapshot(self, category):
        self._dvz_check()
        labels = {'products': _('All matching products'), 'reserved': _('With reservations'),
                  'spare': _('Positive spare'), 'below': _('Below buffer'),
                  'negative': _('Negative spare')}
        return {
            'type': 'ir.actions.act_window', 'name': labels[category],
            'res_model': 'product.product', 'view_mode': 'list,form',
            # Reuse the actual Stock report view, not a second column definition.
            # This also retains inherited extensions and saved list-column settings.
            'views': [(self.env.ref('stock.product_product_stock_tree').id, 'list'), (False, 'form')],
            'search_view_id': (self.env.ref('stock.product_search_form_view_stock_report').id, 'search'),
            'domain': [('id', 'in', self.ids)],
            'context': dict(self._dvz_stock_context(), create=False, edit=False, delete=False,
                            dvz_workspace_snapshot=True),
        }

    def _dvz_stock_context(self):
        return {k: self.env.context[k] for k in ('warehouse_id', 'location', 'lot_id',
                'owner_id', 'package_id', 'compute_child', 'allowed_company_ids') if k in self.env.context}

    def action_dvz_history(self):
        self._dvz_check()
        domain = self._dvz_scope('location_id') + [
            ('product_id', 'in', self.ids), ('location_id.usage', '=', 'internal'),
            ('state', '!=', 'draft'), '|', ('dvz_reserve_id', '!=', False),
            ('picking_type_id.code', 'in', ['outgoing', 'internal'])]
        return {
            'type': 'ir.actions.act_window', 'name': _('Reservation history'),
            'res_model': 'stock.move', 'view_mode': 'list',
            'views': [(self.env.ref('dvz_stock_workspace.history_list').id, 'list')],
            'search_view_id': (self.env.ref('dvz_stock_reserve.view_dvz_reserved_moves_search').id, 'search'),
            'domain': domain, 'context': {'create': False, 'edit': False, 'delete': False},
        }

    @api.model
    def dvz_group_allocations(self, domain, dimension):
        self._dvz_check()
        if dimension not in ('project', 'customer'):
            raise UserError(_('Choose Project or Customer.'))
        products = self.search(domain)
        action = (products.action_dvz_by_project() if dimension == 'project'
                  else products.action_dvz_by_customer())
        if not products:
            action['domain'] = [('id', '=', 0)]
        action['name'] = (_('Reservations by project') if dimension == 'project'
                          else _('Reservations by customer'))
        return action

    dvz_history_link = fields.Char(string='Reservations', compute='_compute_history_link')

    def _compute_history_link(self):
        for product in self:
            product.dvz_history_link = _('Reservations')
