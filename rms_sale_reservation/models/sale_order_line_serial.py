from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.tools.misc import format_datetime

HOLDING_STATUSES = ('active', 'grace', 'confirmed')


class SaleOrderLineSerial(models.Model):
    _inherit = 'sale.order.line.serial'

    # Campos ALMACENADOS en la serie: así un comercial lee quién tiene la serie y hasta cuándo sin necesitar
    # acceso al presupuesto ajeno (las reglas de ``sale.order`` se lo impiden) y sin recorrer relaciones.
    company_id = fields.Many2one(related='sale_order_line_id.company_id', store=True, index=True)
    rms_order_name = fields.Char(related='sale_order_line_id.order_id.name', string='Presupuesto', store=True)
    rms_user_id = fields.Many2one(
        related='sale_order_line_id.order_id.user_id', string='Comercial', store=True, index=True)
    rms_deadline = fields.Datetime(
        related='sale_order_line_id.order_id.rms_reservation_deadline', string='Hasta', store=True)
    rms_released = fields.Boolean(
        string='Liberada', copy=False, index=True,
        help='La serie ya no cuenta como apartada por este pedido aunque siga sin entregarse del todo: '
             'volvió por una devolución, o un administrador de ventas la liberó a mano.')
    rms_status = fields.Selection([
        ('active', 'Reservada'),
        ('grace', 'Caducada (en gracia)'),
        ('confirmed', 'Pedido confirmado'),
        ('delivered', 'Entregada'),
        ('released', 'Liberada'),
        ('cancelled', 'Cancelada'),
    ], string='Situación', compute='_compute_rms_status', store=True, index=True)

    @api.depends('sale_order_line_id.order_id.state', 'sale_order_line_id.order_id.rms_reservation_state',
                 'sale_order_line_id.rms_fully_delivered', 'rms_released')
    def _compute_rms_status(self):
        for serial in self:
            order = serial.sale_order_line_id.order_id
            if order.state == 'sale':
                done = serial.sale_order_line_id.rms_fully_delivered or serial.rms_released
                serial.rms_status = 'delivered' if done else 'confirmed'
            elif order.state in ('draft', 'sent'):
                serial.rms_status = (
                    order.rms_reservation_state if order.rms_reservation_state in ('active', 'grace')
                    else 'released')
            else:
                serial.rms_status = 'cancelled'

    @api.model
    def _rms_holding_domain(self):
        """Reserva viva = pedido confirmado y línea no entregada del todo, O presupuesto con reserva
        activa o en gracia (caducada y liberada, ya no cuenta). Sobre el campo almacenado ``rms_status``."""
        return [('rms_status', 'in', HOLDING_STATUSES)]

    @api.model
    def _rms_reserved_until_label(self, serial):
        if serial.rms_status in ('active', 'grace') and serial.rms_deadline:
            return format_datetime(self.env, serial.rms_deadline)
        return False

    def _rms_holding_message(self, other):
        # Sin cliente (D5): solo comercial, presupuesto y hasta cuándo.
        other = other[0]
        who = other.rms_user_id.name or 'un comercial'
        if other.rms_status == 'confirmed':
            return (f"El número de serie '{other.lot_id.name}' ya está vendido en el pedido {other.rms_order_name} "
                    f"de {who}, pendiente de entrega.")
        until = format_datetime(self.env, other.rms_deadline) if other.rms_deadline else ''
        return (f"El número de serie '{other.lot_id.name}' está reservado por {who} "
                f"(presupuesto {other.rms_order_name}) hasta {until}.")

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

    def action_rms_release(self):
        """«Liberar» (solo administrador de ventas): una serie de un pedido confirmado deja de contar como
        apartada; una de un presupuesto libera la reserva de todo el presupuesto."""
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise AccessError(_('Solo un administrador de ventas puede liberar una reserva.'))
        for serial in self.sudo():
            order = serial.sale_order_line_id.order_id
            if serial.rms_status == 'confirmed':
                serial.rms_released = True
                order.message_post(body=_('Serie %(lot)s liberada a mano por %(user)s.',
                                          lot=serial.lot_id.name, user=self.env.user.name))
                order._rms_on_reservation_released(serial.lot_id)
            elif serial.rms_status in ('active', 'grace'):
                order._rms_release_reservation('expired')
                order.message_post(body=_('Reserva liberada a mano por %s.', self.env.user.name))
