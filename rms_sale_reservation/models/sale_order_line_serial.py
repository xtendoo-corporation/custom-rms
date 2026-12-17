from odoo import api, models
from odoo.tools.misc import format_datetime


class SaleOrderLineSerial(models.Model):
    _inherit = 'sale.order.line.serial'

    @api.model
    def _rms_holding_domain(self):
        """Reserva viva = pedido confirmado y línea no entregada del todo, O presupuesto con reserva
        activa o en gracia (caducada y liberada, ya no cuenta)."""
        return [
            '|',
            '&', ('sale_order_line_id.order_id.state', '=', 'sale'),
                 ('sale_order_line_id.rms_fully_delivered', '=', False),
            '&', ('sale_order_line_id.order_id.state', 'in', ('draft', 'sent')),
                 ('sale_order_line_id.order_id.rms_reservation_state', 'in', ('active', 'grace')),
        ]

    def _rms_holding_message(self, other):
        # Sin cliente (D5): solo comercial, presupuesto y hasta cuándo.
        other = other[0]
        order = other.sale_order_line_id.order_id
        who = order.user_id.name or 'un comercial'
        if order.state == 'sale':
            return (f"El número de serie '{other.lot_id.name}' ya está vendido en el pedido {order.name} "
                    f"de {who}, pendiente de entrega.")
        until = format_datetime(self.env, order.rms_reservation_deadline) if order.rms_reservation_deadline else ''
        return (f"El número de serie '{other.lot_id.name}' está reservado por {who} "
                f"(presupuesto {order.name}) hasta {until}.")

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._rms_start_reservations()
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'lot_id' in vals:
            self._rms_start_reservations()
        return res

    def _rms_start_reservations(self):
        """Series creadas o cambiadas: arranca la reserva de sus presupuestos (D6: solo desde la instalación,
        lo anterior no se toca)."""
        if self.env.context.get('rms_no_reservation'):
            return
        self.sudo().sale_order_line_id.order_id._rms_start_reservation()
