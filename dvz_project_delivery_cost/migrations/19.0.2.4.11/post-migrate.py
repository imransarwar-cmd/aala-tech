"""Backfill missing completed, explicitly SO-linked customer delivery moves."""
import logging
from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Move = env['stock.move'].sudo()
    Cost = env['dvz.project.delivery.cost.line'].sudo()
    domain = [('state', '=', 'done'), ('picking_id', '!=', False),
              ('location_dest_id.usage', '=', 'customer')]
    last_id = 0
    scanned = created = 0
    while True:
        moves = Move.search(domain + [('id', '>', last_id)], order='id', limit=500)
        if not moves:
            break
        last_id = moves[-1].id
        existing_ids = set(Cost.search([('stock_move_id', 'in', moves.ids)]).mapped('stock_move_id').ids)
        missing = moves.filtered(lambda move: move.id not in existing_ids)
        if missing:
            stats = env['dvz.delivery.sync']._dvz_sync_line_analytics(missing)
            created += stats['created']
        scanned += len(moves)
    _logger.info('Delivery costing backfill: scanned %d completed moves, added %d records', scanned, created)
