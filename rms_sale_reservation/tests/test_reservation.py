from datetime import datetime

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import ReservationCase, freeze_time

# 2026-12-18 es viernes.


@tagged('post_install', '-at_install')
class TestReservation(ReservationCase):

    def test_friday_5pm_expires_monday_5pm(self):
        with freeze_time(self.local(2026, 12, 18, 17)):
            order = self._quote(self.user_a, self.lots[0])
            self.assertEqual(order.rms_reservation_state, 'active')
            self.assertEqual(order.rms_reservation_start, self.local(2026, 12, 18, 17))
            self.assertEqual(order.rms_reservation_deadline, self.local(2026, 12, 21, 17))

    def test_weekday_plus_one_day(self):
        with freeze_time(self.local(2026, 12, 16, 10, 30)):  # miércoles
            order = self._quote(self.user_a, self.lots[0])
            self.assertEqual(order.rms_reservation_deadline, self.local(2026, 12, 17, 10, 30))

    def test_holiday_does_not_count(self):
        """Un festivo del calendario (ausencia global) no cuenta como día laborable."""
        self.env['resource.calendar.leaves'].create({
            'name': 'Festivo', 'calendar_id': self.calendar.id, 'resource_id': False,
            'date_from': datetime(2026, 12, 20, 23, 0), 'date_to': datetime(2026, 12, 21, 22, 59)})
        with freeze_time(self.local(2026, 12, 18, 17)):
            order = self._quote(self.user_a, self.lots[0])
            self.assertEqual(order.rms_reservation_deadline, self.local(2026, 12, 22, 17))

    def test_grace_is_two_working_hours(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            order = self._quote(self.user_a, self.lots[0])
            self.assertEqual(order.rms_reservation_grace_deadline, self.local(2026, 12, 17, 12))
        with freeze_time(self.local(2026, 12, 16, 17)):  # caduca jue 17:00: 1 h hoy + 1 h el viernes
            order = self._quote(self.user_a, self.lots[1])
            self.assertEqual(order.rms_reservation_grace_deadline, self.local(2026, 12, 18, 9))

    def test_other_salesman_cannot_add_and_message_hides_customer(self):
        order = self._quote(self.user_a, self.lots[0])
        with self.assertRaises(ValidationError) as ctx:
            self._quote(self.user_b, self.lots[0])
        message = str(ctx.exception)
        self.assertIn('RV-0', message)
        self.assertIn(self.user_a.name, message)
        self.assertIn(order.name, message)
        self.assertNotIn('Cliente secreto', message)

    def test_adding_units_does_not_restart_the_clock(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            order = self._quote(self.user_a, self.lots[0])
            deadline = order.rms_reservation_deadline
        with freeze_time(self.local(2026, 12, 16, 15)):
            line = order.order_line
            line.serial_ids.unlink()  # como el asistente: cantidad antes de crear las series
            line.product_uom_qty = 2
            self.env['sale.order.line.serial'].create([
                {'sale_order_line_id': line.id, 'lot_id': lot.id} for lot in self.lots[:2]])
        self.assertEqual(order.rms_reservation_deadline, deadline)
        self.assertEqual(order.rms_reservation_start, self.local(2026, 12, 16, 10))

    def test_expired_releases_and_reactivation_revalidates(self):
        order = self._quote(self.user_a, self.lots[0])
        order._rms_release_reservation('expired')
        self.assertEqual(order.rms_reservation_state, 'expired')
        # liberada: otro comercial puede cogerla
        other = self._quote(self.user_b, self.lots[0])
        self.assertEqual(other.rms_reservation_state, 'active')
        # el primero ya no puede reservar de nuevo
        with self.assertRaises(ValidationError):
            order.action_rms_reserve_again()
        other.action_cancel()
        order.action_rms_reserve_again()
        self.assertEqual(order.rms_reservation_state, 'active')

    def test_confirm_expired_needs_free_units(self):
        order = self._quote(self.user_a, self.lots[0])
        order._rms_release_reservation('expired')
        self._quote(self.user_b, self.lots[0])
        with self.assertRaises(ValidationError):
            order.action_confirm()

    def test_confirm_marks_done_and_picking_reserves_the_lot(self):
        order = self._quote(self.user_a, self.lots[2])
        order.action_confirm()
        self.assertEqual(order.rms_reservation_state, 'done')
        order.picking_ids.action_assign()
        self.assertEqual(order.picking_ids.move_line_ids.lot_id, self.lots[2])

    def test_legacy_quote_without_reservation_does_not_hold(self):
        """D6: lo anterior a la instalación (estado «none») no reserva."""
        order = self._quote(self.user_a, self.lots[3])
        order.write({'rms_reservation_state': 'none'})
        self.assertFalse(self.lots[3].rms_held)
        other = self._quote(self.user_b, self.lots[3])
        self.assertTrue(other.rms_reservation_state == 'active')
