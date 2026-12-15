"""Safe upgrade: do not mutate historic stock moves or delivery records.

Historical delivery lines may be synchronized afterward using the existing
administrator action in Settings -> Delivery Costing: Backfill Deliveries.
"""
import logging
_logger = logging.getLogger(__name__)

def migrate(cr, version):
    _logger.info("Delivery costing upgraded without automatic historical stock backfill; run the manual synchronization action after verifying stock references.")
