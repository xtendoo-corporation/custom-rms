from odoo import models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        self._rms_release_returned_serials()
        return moves

    def _rms_release_returned_serials(self):
        """Devolución hecha de una serie vendida: vuelve al stock y queda libre (no se queda «apartada para
        siempre» por el pedido original, aunque la devolución baje la cantidad entregada)."""
        returns = self.filtered(lambda m: m.state == 'done' and m.origin_returned_move_id
                                and m.location_dest_id.usage == 'internal')
        for move in returns:
            line = move.origin_returned_move_id.sale_line_id
            lots = move.move_line_ids.lot_id
            if not (line and lots):
                continue
            serials = line.sudo().serial_ids.filtered(lambda s: s.lot_id in lots and not s.rms_released)
            if serials:
                serials.rms_released = True
