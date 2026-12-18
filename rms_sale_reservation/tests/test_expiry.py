from odoo.tests import tagged

from .common import ReservationCase, freeze_time


@tagged('post_install', '-at_install')
class TestExpiry(ReservationCase):

    def _activities(self, order):
        return order.activity_ids.filtered(
            lambda a: a.activity_type_id == self.env.ref('rms_sale_reservation.mail_activity_type_rms_reservation'))

    def test_active_to_grace_to_released(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            order = self._quote(self.user_a, self.lots[0])
        lot = self.lots[0]
        # aún en plazo: el cron no hace nada
        with freeze_time(self.local(2026, 12, 17, 9, 59)):
            self.env['sale.order']._cron_rms_reservation_expire()
            self.assertEqual(order.rms_reservation_state, 'active')
        # caducada: gracia + actividad al comercial, la serie SIGUE apartada
        with freeze_time(self.local(2026, 12, 17, 10, 1)):
            self.env['sale.order']._cron_rms_reservation_expire()
            self.assertEqual(order.rms_reservation_state, 'grace')
            activity = self._activities(order)
            self.assertEqual(len(activity), 1)
            self.assertEqual(activity.user_id, self.user_a)
            self.assertIn('Reserva caducada', activity.summary)
            lot.invalidate_recordset()
            self.assertTrue(lot.rms_held)
        # gracia sin ampliar (2 h laborables): se liberan las unidades, el presupuesto sigue vivo
        with freeze_time(self.local(2026, 12, 17, 12, 1)):
            self.env['sale.order']._cron_rms_reservation_expire()
            self.assertEqual(order.rms_reservation_state, 'expired')
            self.assertEqual(order.state, 'draft')
            self.assertEqual(order.order_line.serial_ids.lot_id, lot)
            lot.invalidate_recordset()
            self.assertFalse(lot.rms_held)
            self.assertFalse(self._activities(order))
            # y otro comercial ya puede reservarla
            self.assertEqual(self._quote(self.user_b, lot).rms_reservation_state, 'active')

    def test_extension_during_grace_cancels_release(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            order = self._quote(self.user_a, self.lots[0])
        with freeze_time(self.local(2026, 12, 17, 10, 30)):
            self.env['sale.order']._cron_rms_reservation_expire()
            self.assertEqual(order.rms_reservation_state, 'grace')
            self.env['rms.sale.reservation.extend.wizard'].with_user(self.user_a).create(
                {'order_id': order.id, 'days': 1}).action_extend()
            self.assertEqual(order.rms_reservation_state, 'active')
            self.assertFalse(self._activities(order))
        with freeze_time(self.local(2026, 12, 17, 13)):
            self.env['sale.order']._cron_rms_reservation_expire()
            self.assertEqual(order.rms_reservation_state, 'active')

    def test_confirmed_or_cancelled_orders_are_not_touched(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            confirmed = self._quote(self.user_a, self.lots[0])
            confirmed.action_confirm()
            cancelled = self._quote(self.user_a, self.lots[1])
            cancelled.action_cancel()
        with freeze_time(self.local(2026, 12, 30, 10)):
            self.env['sale.order']._cron_rms_reservation_expire()
        self.assertEqual(confirmed.rms_reservation_state, 'done')
        self.assertEqual(cancelled.rms_reservation_state, 'none')

    def test_inactive_salesman_falls_back_to_team_leader(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            order = self._quote(self.user_a, self.lots[0])
        team = self.env['crm.team'].create({'name': 'Equipo RV', 'user_id': self.manager.id})
        order.sudo().team_id = team
        self.user_a.active = False
        with freeze_time(self.local(2026, 12, 17, 10, 5)):
            self.env['sale.order']._cron_rms_reservation_expire()
            self.assertEqual(self._activities(order).user_id, self.manager)

    def test_cron_is_installed_every_15_minutes(self):
        cron = self.env.ref('rms_sale_reservation.ir_cron_rms_reservation_expire')
        self.assertEqual((cron.interval_number, cron.interval_type), (15, 'minutes'))
