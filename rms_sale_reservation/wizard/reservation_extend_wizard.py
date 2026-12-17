from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_datetime


class ReservationExtendWizard(models.TransientModel):
    _name = 'rms.sale.reservation.extend.wizard'
    _description = 'Ampliar la reserva de un presupuesto'

    order_id = fields.Many2one('sale.order', required=True, readonly=True)
    current_deadline = fields.Datetime(related='order_id.rms_reservation_deadline', readonly=True)
    days = fields.Integer(string='Ampliar (días laborables)', default=1, required=True)
    new_deadline = fields.Datetime(string='Nueva fecha límite', compute='_compute_new_deadline')
    max_deadline = fields.Datetime(
        string='Tope del comercial', compute='_compute_new_deadline',
        help='Inicio de la reserva + máximo de días laborables. Más allá, solo un administrador de ventas.')
    is_supervisor = fields.Boolean(compute='_compute_is_supervisor')

    def _compute_is_supervisor(self):
        supervisor = self.env.user.has_group('sales_team.group_sale_manager')
        for wiz in self:
            wiz.is_supervisor = supervisor

    @api.depends('order_id', 'days')
    def _compute_new_deadline(self):
        for wiz in self:
            order = wiz.order_id.sudo()
            if not order or order.rms_reservation_state not in ('active', 'grace') or wiz.days < 1:
                wiz.new_deadline = wiz.max_deadline = False
                continue
            base = max(order.rms_reservation_deadline, fields.Datetime.now())
            wiz.new_deadline = order._rms_plan_workdays(base, wiz.days)
            wiz.max_deadline = order._rms_max_deadline()

    def action_extend(self):
        self.ensure_one()
        order = self.order_id
        order.check_access('write')
        order = order.sudo()
        if order.rms_reservation_state not in ('active', 'grace') or order.state not in ('draft', 'sent'):
            raise UserError(_('Solo se puede ampliar una reserva activa o en gracia.'))
        if self.days < 1:
            raise UserError(_('Indica al menos 1 día laborable.'))
        if not self.is_supervisor and self.new_deadline > self.max_deadline:
            raise UserError(_(
                'Un comercial puede ampliar la reserva hasta %(tope)s (%(dias)s días laborables desde su inicio). '
                'Para ir más allá pídeselo a un administrador de ventas.',
                tope=format_datetime(self.env, self.max_deadline),
                dias=order._rms_param_int('rms_sale_reservation.max_days', 5)))
        order._rms_extend_reservation(self.new_deadline)
        return {'type': 'ir.actions.act_window_close'}
