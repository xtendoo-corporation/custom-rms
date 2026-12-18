from odoo import _, api, fields, models
from odoo.tools.misc import format_datetime


class StockLot(models.Model):
    _inherit = 'stock.lot'

    rms_held = fields.Boolean(
        string='Ocupada', compute='_compute_rms_held', search='_search_rms_held',
        help='La serie está apartada: reserva viva en un presupuesto o pedido confirmado sin entregar. '
             'FUENTE ÚNICA para los paquetes: un paquete solo se ofrece si ninguna de sus series está ocupada.')

    rms_hold_text = fields.Char(string='Reserva', compute='_compute_rms_hold_text')

    @api.depends_context('uid')
    def _compute_rms_hold_text(self):
        info = self._rms_holding_info()
        for lot in self:
            data = info.get(lot.id)
            if not data:
                lot.rms_hold_text = False
                continue
            who = self.env['res.users'].sudo().browse(data['user_id']).name or 'un comercial'
            if data['state'] == 'confirmed':
                lot.rms_hold_text = _('Vendida en el pedido %(order)s de %(user)s, pendiente de entrega.',
                                      order=data['order_name'], user=who)
            else:
                lot.rms_hold_text = _(
                    'Reservada por %(user)s (presupuesto %(order)s) hasta %(until)s.',
                    user=who, order=data['order_name'],
                    until=format_datetime(self.env, data['deadline']) if data['deadline'] else '')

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
            confirmed = serial.rms_status == 'confirmed'
            info[serial.lot_id.id] = {
                'order_name': serial.rms_order_name,
                'user_id': serial.rms_user_id.id,
                'deadline': False if confirmed else serial.rms_deadline,
                'state': serial.rms_status,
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
