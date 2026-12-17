from odoo import api, fields, models


class StockLot(models.Model):
    _inherit = 'stock.lot'

    rms_held = fields.Boolean(
        string='Ocupada', compute='_compute_rms_held', search='_search_rms_held',
        help='La serie está apartada: reserva viva en un presupuesto o pedido confirmado sin entregar. '
             'FUENTE ÚNICA para los paquetes: un paquete solo se ofrece si ninguna de sus series está ocupada.')

    # ------------------------------------------------------------------
    # API de contrato (lectura, sudo acotado) para el módulo de paquetes
    # ------------------------------------------------------------------
    def _rms_holding_serials(self):
        Serial = self.env['sale.order.line.serial'].sudo()
        return Serial.search([('lot_id', 'in', self.ids)] + Serial._rms_holding_domain())

    def _rms_is_held(self):
        """{lot_id: bool} en una sola consulta."""
        held = set(self._rms_holding_serials().lot_id.ids)
        return {lot.id: lot.id in held for lot in self}

    def _rms_holding_info(self):
        """{lot_id: {'order_name', 'user_id', 'deadline', 'state'}} de las series ocupadas.
        ``state``: 'active' | 'grace' | 'confirmed'. Sin cliente (privacidad)."""
        info = {}
        for serial in self._rms_holding_serials():
            order = serial.sale_order_line_id.order_id
            info[serial.lot_id.id] = {
                'order_name': order.name,
                'user_id': order.user_id.id,
                'deadline': order.rms_reservation_deadline if order.state != 'sale' else False,
                'state': 'confirmed' if order.state == 'sale' else order.rms_reservation_state,
            }
        return info

    @api.depends_context('uid')
    def _compute_rms_held(self):
        held = self._rms_is_held()
        for lot in self:
            lot.rms_held = held.get(lot.id, False)

    def _search_rms_held(self, operator, value):
        if operator not in ('=', '!='):
            raise NotImplementedError('rms_held solo admite = y !=')
        Serial = self.env['sale.order.line.serial'].sudo()
        lots = Serial.search(Serial._rms_holding_domain()).lot_id
        positive = (operator == '=') == bool(value)
        return [('id', 'in' if positive else 'not in', lots.ids)]
