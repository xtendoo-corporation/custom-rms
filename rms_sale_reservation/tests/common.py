from datetime import datetime

from odoo.tests.common import TransactionCase

try:
    from freezegun import freeze_time
except ImportError:  # pragma: no cover
    freeze_time = None


class ReservationCase(TransactionCase):
    """Base: calendario de la compañía L-V 8-17 en Madrid, varios comerciales y series Ex-Demo en stock."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.calendar = cls.company.resource_calendar_id
        cls.calendar.tz = 'Europe/Madrid'
        cls.calendar.attendance_ids.unlink()
        for day in range(5):
            for hf, ht in ((8, 13), (14, 18)):
                cls.env['resource.calendar.attendance'].create({
                    'calendar_id': cls.calendar.id, 'name': 'd%d' % day, 'dayofweek': str(day),
                    'hour_from': hf, 'hour_to': ht, 'day_period': 'morning' if hf < 12 else 'afternoon'})
        for key in ('default_days', 'max_days', 'grace_hours'):
            cls.env['ir.config_parameter'].set_param('rms_sale_reservation.' + key, '')
        cls.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
        group = cls.env.ref('sales_team.group_sale_salesman')
        cls.user_a = cls._user('rms_res_a', group)
        cls.user_b = cls._user('rms_res_b', group)
        cls.manager = cls._user('rms_res_mgr', cls.env.ref('sales_team.group_sale_manager'))
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente secreto SL'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo reserva', 'list_price': 100.0, 'is_storable': True, 'tracking': 'serial'})
        cls.location = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1).lot_stock_id
        state = cls.env.ref('rms_product_state.state_ex_demo')
        cls.lots = cls.env['stock.lot']
        for i in range(5):
            lot = cls.env['stock.lot'].create({
                'name': 'RV-%d' % i, 'product_id': cls.product.id, 'company_id': cls.company.id,
                'product_state_id': state.id, 'custom_price': 100.0})
            cls.env['stock.quant']._update_available_quantity(cls.product, cls.location, 1.0, lot_id=lot)
            cls.lots |= lot

    @classmethod
    def _user(cls, login, group):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'email': login + '@example.com',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id, group.id])]})

    def _quote(self, user, lots):
        """Presupuesto de ``user`` con una línea que lleva ``lots`` como series."""
        order = self.env['sale.order'].with_user(user).create({
            'partner_id': self.partner.id, 'user_id': user.id})
        line = self.env['sale.order.line'].with_user(user).create({
            'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': len(lots)})
        self.env['sale.order.line.serial'].with_user(user).create(
            [{'sale_order_line_id': line.id, 'lot_id': lot.id} for lot in lots])
        return order

    @staticmethod
    def local(y, m, d, h, mi=0):
        """Datetime UTC naive de una hora local de Madrid (invierno: UTC+1)."""
        return datetime(y, m, d, h - 1, mi)
