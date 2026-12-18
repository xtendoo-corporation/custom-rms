from datetime import datetime, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import format_datetime

from .res_config_settings import PARAM_DEFAULT_DAYS, PARAM_GRACE_HOURS, PARAM_MAX_DAYS

LIVE_STATES = ('active', 'grace')


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    rms_reservation_state = fields.Selection([
        ('none', 'Sin reserva'),
        ('active', 'Reservada'),
        ('grace', 'Caducada (en gracia)'),
        ('expired', 'Liberada'),
        ('done', 'Confirmada'),
    ], string='Reserva de series', default='none', copy=False, readonly=True, index=True, tracking=True)
    rms_reservation_start = fields.Datetime(string='Reserva desde', copy=False, readonly=True)
    rms_reservation_deadline = fields.Datetime(
        string='Reservada hasta', copy=False, readonly=True, tracking=True,
        help='Fecha límite de la reserva (días laborables del calendario de la compañía).')
    rms_reservation_grace_deadline = fields.Datetime(
        string='Gracia hasta', copy=False, readonly=True,
        help='Pasado el plazo, hasta esta hora puedes ampliar la reserva; después se liberan las unidades.')
    rms_reservation_needed = fields.Boolean(
        string='Tiene series que reservar', compute='_compute_rms_reservation_needed')

    @api.depends('order_line.serial_ids')
    def _compute_rms_reservation_needed(self):
        for order in self:
            order.rms_reservation_needed = bool(order.order_line.serial_ids)

    # ------------------------------------------------------------------
    # Calendario laboral
    # ------------------------------------------------------------------
    def _rms_param_int(self, key, default):
        value = self.env['ir.config_parameter'].sudo().get_param(key)
        try:
            return int(value) if value not in (None, False, '') else default
        except ValueError:
            return default

    def _rms_calendar(self):
        self.ensure_one()
        return self.company_id.sudo().resource_calendar_id

    def _rms_plan_workdays(self, start, days):
        """``start`` + ``days`` días laborables, a la MISMA hora local (24 h laborables = 1 día
        laborable): viernes 17:00 + 1 → lunes 17:00. Calendario de la compañía con sus festivos."""
        self.ensure_one()
        calendar = self._rms_calendar()
        tz = pytz.timezone(calendar.tz or self.env.user.tz or 'UTC')
        local = pytz.utc.localize(start).astimezone(tz)
        if days <= 0:
            return start
        found = 0
        window_from = local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        for _n in range(60):  # hasta ~2 años de calendario
            window_to = window_from + timedelta(days=14)
            intervals = calendar.sudo()._work_intervals_batch(window_from, window_to)[False]
            workdates = sorted({i[0].astimezone(tz).date() for i in intervals})
            for date in workdates:
                found += 1
                if found == days:
                    target = tz.localize(datetime.combine(date, local.time()))
                    return target.astimezone(pytz.utc).replace(tzinfo=None)
            window_from = window_to
        raise ValidationError(_('El calendario laboral de la compañía no tiene días laborables.'))

    def _rms_plan_grace(self, deadline):
        """``deadline`` + horas de gracia laborables."""
        self.ensure_one()
        hours = self._rms_param_int(PARAM_GRACE_HOURS, 2)
        calendar = self._rms_calendar()
        tz = pytz.timezone(calendar.tz or self.env.user.tz or 'UTC')
        local = pytz.utc.localize(deadline).astimezone(tz)
        planned = calendar.sudo().plan_hours(hours, local, compute_leaves=True)
        if not planned:
            return deadline + timedelta(hours=hours)
        return planned.astimezone(pytz.utc).replace(tzinfo=None)

    def _rms_default_deadline(self, start):
        return self._rms_plan_workdays(start, self._rms_param_int(PARAM_DEFAULT_DAYS, 1))

    def _rms_max_deadline(self):
        """Tope del comercial: desde el INICIO de la reserva (las ampliaciones encadenadas no lo saltan)."""
        self.ensure_one()
        return self._rms_plan_workdays(
            self.rms_reservation_start or fields.Datetime.now(), self._rms_param_int(PARAM_MAX_DAYS, 5))

    # ------------------------------------------------------------------
    # Ciclo de la reserva
    # ------------------------------------------------------------------
    def _rms_reservation_lots(self):
        self.ensure_one()
        return self.order_line.serial_ids.lot_id

    def _rms_start_reservation(self):
        """Arranca la reserva de los presupuestos sin ella (o liberada). Añadir series a una reserva viva NO
        reinicia el plazo. Reactivar una liberada revalida que las series sigan libres."""
        started = self.browse()
        now = fields.Datetime.now()
        for order in self.filtered(lambda o: o.state in ('draft', 'sent')
                                   and o.rms_reservation_state in ('none', 'expired')
                                   and o.order_line.serial_ids):
            deadline = order._rms_default_deadline(now)
            order.write({
                'rms_reservation_state': 'active',
                'rms_reservation_start': now,
                'rms_reservation_deadline': deadline,
                'rms_reservation_grace_deadline': order._rms_plan_grace(deadline),
            })
            # Ahora sus series cuentan como apartadas: que ninguna esté ya en manos de otro.
            order.order_line.serial_ids._check_lot_not_sold_elsewhere()
            started |= order
        for order in started:
            order._rms_on_reservation_started(order._rms_reservation_lots())
        return started

    def action_rms_reserve_again(self):
        """«Reservar de nuevo» una reserva liberada: nuevo plazo si las unidades siguen libres."""
        self._rms_start_reservation()

    def _rms_release_reservation(self, new_state='expired'):
        for order in self:
            lots = order._rms_reservation_lots()
            was_live = order.rms_reservation_state in LIVE_STATES + ('done',)
            order.rms_reservation_state = new_state
            if was_live and lots:
                order._rms_on_reservation_released(lots)

    # Eventos para quien quiera colgarse (paquetes): métodos vacíos, heredar con super().
    def _rms_on_reservation_started(self, lots):
        """Las series ``lots`` de este presupuesto acaban de quedar reservadas."""

    def _rms_on_reservation_released(self, lots):
        """Las series ``lots`` dejan de estar reservadas por este presupuesto (caducidad o cancelación)."""

    def action_rms_extend_reservation(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Ampliar reserva'),
            'res_model': 'rms.sale.reservation.extend.wizard',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {'default_order_id': self.id},
        }

    def _rms_extend_reservation(self, new_deadline):
        """Fija una nueva fecha límite (el permiso se comprueba en el asistente). Desde la gracia vuelve a
        «Reservada» y cierra el aviso."""
        for order in self:
            old = order.rms_reservation_deadline
            order.write({
                'rms_reservation_state': 'active',
                'rms_reservation_deadline': new_deadline,
                'rms_reservation_grace_deadline': order._rms_plan_grace(new_deadline),
            })
            order._rms_close_reservation_activities(_('Reserva ampliada'))
            order.message_post(body=_(
                'Reserva ampliada por %(user)s: de %(old)s a %(new)s.',
                user=self.env.user.name, old=format_datetime(self.env, old),
                new=format_datetime(self.env, new_deadline)))

    def _rms_close_reservation_activities(self, feedback):
        activity_type = self.env.ref('rms_sale_reservation.mail_activity_type_rms_reservation')
        self.activity_ids.filtered(lambda a: a.activity_type_id == activity_type).action_feedback(feedback=feedback)

    # ------------------------------------------------------------------
    # Caducidad (cron): activa → gracia → liberada
    # ------------------------------------------------------------------
    def _rms_activity_user(self):
        self.ensure_one()
        candidates = (self.user_id, self.team_id.user_id, self.create_uid)
        return next((user for user in candidates if user and user.active and not user.share), self.env.user)

    def _rms_lock_still(self, state, field, now):
        """Vuelve a leer los pedidos con bloqueo (SKIP LOCKED): si una ampliación los tiene cogidos o ya los
        movió, el cron los deja para la siguiente pasada."""
        if not self:
            return self
        self.env.cr.execute(
            f'SELECT id FROM sale_order WHERE id IN %s AND rms_reservation_state = %s AND {field} <= %s '
            'FOR UPDATE SKIP LOCKED', (tuple(self.ids), state, now))
        return self.browse([row[0] for row in self.env.cr.fetchall()])

    @api.model
    def _cron_rms_reservation_expire(self):
        """Cada 15 min, todas las compañías: reservas vencidas → gracia (aviso al comercial);
        gracia vencida → se liberan las unidades (el presupuesto sigue vivo)."""
        now = fields.Datetime.now()
        Order = self.sudo().with_context(active_test=False)
        to_grace = Order.search([
            ('rms_reservation_state', '=', 'active'), ('rms_reservation_deadline', '<=', now),
            ('state', 'in', ('draft', 'sent'))])
        for order in to_grace._rms_lock_still('active', 'rms_reservation_deadline', now):
            order._rms_enter_grace()
        to_free = Order.search([
            ('rms_reservation_state', '=', 'grace'), ('rms_reservation_grace_deadline', '<=', now),
            ('state', 'in', ('draft', 'sent'))])
        for order in to_free._rms_lock_still('grace', 'rms_reservation_grace_deadline', now):
            order._rms_expire()
        return True

    def _rms_enter_grace(self):
        self.ensure_one()
        user = self._rms_activity_user()
        until = format_datetime(self.with_user(user).env, self.rms_reservation_grace_deadline, tz=user.tz or None)
        self.rms_reservation_state = 'grace'
        self.activity_schedule(
            'rms_sale_reservation.mail_activity_type_rms_reservation',
            summary=_('Reserva caducada: llama al cliente antes de %s', until),
            note=_('La reserva de las series de %(order)s ha caducado. Amplíala antes de esa hora '
                   'o se liberarán las unidades (el presupuesto sigue vivo).', order=self.name),
            user_id=user.id)
        self.message_post(body=_('La reserva ha caducado. Gracia hasta %s.', until))

    def _rms_expire(self):
        self.ensure_one()
        self._rms_close_reservation_activities(_('Reserva liberada'))
        self._rms_release_reservation('expired')
        self.message_post(body=_('Reserva liberada: las unidades vuelven a estar disponibles para otros. '
                                 'El presupuesto sigue vivo; puedes reservar de nuevo si siguen libres.'))

    def action_confirm(self):
        # Una reserva liberada puede haber perdido sus series a favor de otro: se revalida antes de confirmar.
        for order in self.filtered(lambda o: o.rms_reservation_state in ('none', 'expired')):
            order.order_line.serial_ids._check_lot_not_sold_elsewhere()
        res = super().action_confirm()
        confirmed = self.filtered(lambda o: o.state == 'sale' and o.order_line.serial_ids)
        for order in confirmed:
            order.rms_reservation_state = 'done'
        return res

    def _action_cancel(self):
        live = self.filtered(lambda o: o.rms_reservation_state != 'none')
        lots = {order.id: order._rms_reservation_lots() for order in live}
        res = super()._action_cancel()
        for order in live:
            order.rms_reservation_state = 'none'
            if lots[order.id]:
                order._rms_on_reservation_released(lots[order.id])
        return res
