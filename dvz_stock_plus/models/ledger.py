from odoo import api, fields, models, _
from .config import is_enabled


class DvzPlusSnapshot(models.Model):
    _name = 'dvz.plus.snapshot'
    _description = 'DVZ Stock Allocation Last Audited Snapshot'
    _order = 'id desc'
    _sql_constraints = [
        ('unique_move', 'unique(move_id)', 'One audit snapshot per move is permitted.'),
    ]

    move_id = fields.Many2one('stock.move', required=True, index=True, readonly=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', related='move_id.company_id', store=True, readonly=True)
    reserved_qty = fields.Float(digits='Product Unit', readonly=True)
    delivered_qty = fields.Float(digits='Product Unit', readonly=True)
    demand_qty = fields.Float(digits='Product Unit', readonly=True)
    status = fields.Char(readonly=True)
    checked_at = fields.Datetime(readonly=True)

    @api.model
    def sync_moves(self, moves):
        """Snapshot on request or cron; append an audit event only on a detected change.

        This is a periodic audit, not an exact event-time journal. No stock edits.
        """
        if not is_enabled(self.env, 'audit', True):
            return 0
        Snapshot = self.sudo()
        Event = self.env['dvz.plus.event'].sudo()
        now = fields.Datetime.now()
        snapshots = {s.move_id.id: s for s in Snapshot.search([('move_id', 'in', moves.ids)])}
        changed = 0
        for move in moves:
            state = move.dvz_report_status or move.state
            reserved = float(move.dvz_current_reserved_qty)
            delivered = float(move.dvz_delivered_qty)
            demand = float(move.product_uom_qty)
            snap = snapshots.get(move.id)
            if not snap:
                snap = Snapshot.create({
                    'move_id': move.id, 'reserved_qty': reserved,
                    'delivered_qty': delivered, 'demand_qty': demand,
                    'status': state, 'checked_at': now,
                })
                Event.create({
                    'move_id': move.id, 'event_type': 'initial',
                    'reserved_before': 0.0, 'reserved_after': reserved,
                    'delivered_before': 0.0, 'delivered_after': delivered,
                    'demand_qty': demand, 'status_before': '', 'status_after': state,
                })
                changed += 1
                continue
            if (abs(snap.reserved_qty - reserved) > 0.000001
                    or abs(snap.delivered_qty - delivered) > 0.000001
                    or abs(snap.demand_qty - demand) > 0.000001
                    or snap.status != state):
                Event.create({
                    'move_id': move.id, 'event_type': 'change',
                    'reserved_before': snap.reserved_qty, 'reserved_after': reserved,
                    'delivered_before': snap.delivered_qty, 'delivered_after': delivered,
                    'demand_qty': demand, 'status_before': snap.status or '',
                    'status_after': state,
                })
                snap.write({'reserved_qty': reserved, 'delivered_qty': delivered,
                            'demand_qty': demand, 'status': state, 'checked_at': now})
                changed += 1
            else:
                snap.checked_at = now
        return changed

    @api.model
    def cron_sync(self):
        if not is_enabled(self.env, 'audit', True):
            return
        params = self.env['ir.config_parameter'].sudo()
        cursor = int(params.get_param('dvz_stock_plus.audit_cursor', '0') or '0')
        Move = self.env['stock.move'].sudo()
        domain = [('id', '>', cursor), ('product_uom_qty', '>', 0), '|',
                  ('picking_type_id.code', 'in', ['outgoing', 'internal']),
                  ('dvz_reserve_id', '!=', False)]
        moves = Move.search(domain, order='id', limit=500)
        if not moves:
            params.set_param('dvz_stock_plus.audit_cursor', '0')
            return
        self.sync_moves(moves)
        params.set_param('dvz_stock_plus.audit_cursor', str(moves[-1].id))


class DvzPlusEvent(models.Model):
    _name = 'dvz.plus.event'
    _description = 'DVZ Stock Allocation Audit Event'
    _order = 'id desc'

    move_id = fields.Many2one('stock.move', required=True, ondelete='restrict', index=True, readonly=True)
    company_id = fields.Many2one('res.company', related='move_id.company_id', store=True, readonly=True)
    project_id = fields.Many2one('project.project', related='move_id.dvz_project_id', store=True, readonly=True)
    customer_id = fields.Many2one('res.partner', related='move_id.dvz_report_customer_id', store=True, readonly=True)
    product_id = fields.Many2one('product.product', related='move_id.product_id', store=True, readonly=True)
    source_type = fields.Selection(related='move_id.dvz_reservation_kind', store=True, readonly=True)
    event_type = fields.Selection([('initial', 'First Observed'), ('change', 'Quantity / Status Change')], readonly=True)
    reserved_before = fields.Float(digits='Product Unit', readonly=True)
    reserved_after = fields.Float(digits='Product Unit', readonly=True)
    delivered_before = fields.Float(digits='Product Unit', readonly=True)
    delivered_after = fields.Float(digits='Product Unit', readonly=True)
    demand_qty = fields.Float(digits='Product Unit', readonly=True)
    status_before = fields.Char(readonly=True)
    status_after = fields.Char(readonly=True)
    observed_at = fields.Datetime(default=fields.Datetime.now, readonly=True)
