from odoo import api, fields, models

DIRECTIONS = [
    ('in', 'Entrada'),
    ('out', 'Salida'),
    ('internal', 'Interno'),
    ('other', 'Fuera del almacén'),
]


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    rms_direction = fields.Selection(
        DIRECTIONS, string='Entrada/Salida', compute='_compute_rms_direction', store=True,
        help="Entrada: el destino es nuestro almacén y el origen no (compra, devolución del cliente o de "
             "un depósito, ajuste positivo). Salida: sale de nuestro almacén hacia cliente, depósito, "
             "proveedor o ajuste negativo. Interno: entre ubicaciones de nuestro almacén. Fuera del almacén: "
             "no toca nuestro almacén (p. ej. venta desde un depósito del cliente).")

    @api.model
    def _rms_in_warehouse(self, location):
        return bool(location) and location.usage == 'internal' and bool(location.warehouse_id)

    @api.depends('location_id.usage', 'location_id.warehouse_id',
                 'location_dest_id.usage', 'location_dest_id.warehouse_id')
    def _compute_rms_direction(self):
        for line in self:
            src = self._rms_in_warehouse(line.location_id)
            dest = self._rms_in_warehouse(line.location_dest_id)
            if dest and src:
                line.rms_direction = 'internal'
            elif dest:
                line.rms_direction = 'in'
            elif src:
                line.rms_direction = 'out'
            else:
                line.rms_direction = 'other'

    def _rms_demo_block_kind(self):
        """Un Demo puede ir al depósito del cliente y volver; vender el depósito, no."""
        self.ensure_one()
        deposit_kind = self.picking_id.picking_type_id.rms_deposit_kind
        if deposit_kind in ('out', 'return'):
            return False
        if deposit_kind == 'sale' and self.move_id.sale_line_id:
            return 'deposit_sale'
        return super()._rms_demo_block_kind()
