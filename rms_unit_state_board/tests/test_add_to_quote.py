from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user

from .. import uninstall_hook


@tagged('post_install', '-at_install')
class TestAddToQuote(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.salesman = new_test_user(cls.env, login='board_quote_salesman',
                                     groups='base.group_user,sales_team.group_sale_salesman')
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente cajas'})
        cls.product = cls.env['product.product'].create({
            'name': 'Caja tablero', 'is_storable': True, 'tracking': 'serial',
        })
        cls.location = cls.env['stock.warehouse'].search([
            ('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        cls.params = cls.env['ir.config_parameter'].sudo()

    def setUp(self):
        super().setUp()
        self.params.set_param('rms_unit_state_board.add_to_quote', 'False')
        self.params.set_param('rms_sale_unit_state.salesperson_boxes', 'False')
        self.params.set_param('rms_sale_unit_state.sell_discontinued', 'False')
        with self.assertRaises(AccessError):
            self.env['stock.lot'].with_user(self.salesman).check_access('read')

    def _lot(self, name, state='ex_demo', product=None):
        product = product or self.product
        lot = self.env['stock.lot'].create({
            'name': name, 'product_id': product.id, 'company_id': self.env.company.id,
            'product_state_id': self.env.ref('rms_product_state.state_' + state).id,
            'custom_price': 500,
        })
        self.env['stock.quant']._update_available_quantity(product, self.location, 1, lot_id=lot)
        return lot

    def _row(self, lot):
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env['rms.unit.state.board'].search([
            ('lot_id', '=', lot.id), ('company_id', '=', self.env.company.id), ('source', '=', 'stock'),
        ], limit=1)

    def _wizard(self, row, **vals):
        return self.env['rms.unit.board.add.wizard'].with_user(self.salesman).create({
            'board_id': row.id, **vals,
        })

    def _enable(self):
        self.params.set_param('rms_unit_state_board.add_to_quote', 'True')
        self.params.set_param('rms_sale_unit_state.salesperson_boxes', 'True')
        self.env.invalidate_all()

    def test_visibility(self):
        ex = self._lot('QUOTE-EX')
        second = self._lot('QUOTE-SECOND', 'second_hand')
        demo = self._lot('QUOTE-DEMO', 'demo')
        product = self.env['product.product'].create({
            'name': 'Producto descontinuado', 'is_storable': True, 'tracking': 'serial',
            'product_state_id': self.env.ref('rms_product_state.state_discontinued').id,
        })
        discontinued = self._lot('QUOTE-DISC', 'new', product)
        rows = [self._row(lot) for lot in (ex, second, demo, discontinued)]
        self.assertTrue(all(rows))
        self.assertFalse(any(row.can_add_to_quote for row in rows))
        view = self.env['rms.unit.state.board'].with_user(self.salesman).get_view(view_type='list')
        self.assertNotIn('action_add_to_quote', view['arch'])
        self._enable()
        view = self.env['rms.unit.state.board'].with_user(self.salesman).get_view(view_type='list')
        self.assertIn('action_add_to_quote', view['arch'])
        self.assertEqual([row.can_add_to_quote for row in rows], [True, True, False, False])
        self.params.set_param('rms_sale_unit_state.sell_discontinued', 'True')
        self.env.invalidate_all()
        self.assertTrue(rows[3].can_add_to_quote)
        session = self.env['rms.stock.count.session'].create({'location_id': self.location.id})
        operator = self.env['rms.stock.count.operator'].create({'session_id': session.id, 'name': 'Operario'})
        self.env['rms.stock.count.scan'].create({
            'session_id': session.id, 'operator_id': operator.id, 'code': 'QUOTE-SCAN',
            'scan_type': 'serial', 'lot_name': 'QUOTE-SCAN', 'product_id': self.product.id,
            'product_state_id': self.env.ref('rms_product_state.state_ex_demo').id,
        })
        self.env.flush_all()
        row = self.env['rms.unit.state.board'].search([('serial', '=', 'QUOTE-SCAN')])
        self.assertEqual(row.source, 'count')
        self.assertFalse(row.can_add_to_quote)

    def test_new_and_existing_quote(self):
        self._enable()
        first = self._lot('QUOTE-NEW')
        row = self._row(first)
        action = self._wizard(row, destination='new', partner_id=self.partner.id).action_confirm()
        order = self.env['sale.order'].browse(action['res_id'])
        self.assertEqual(order.user_id, self.salesman)
        self.assertEqual(order.order_line.serial_ids.lot_id, first)
        self.assertEqual(self._row(first).situation, 'reserved')
        second = self._lot('QUOTE-EXISTING')
        self._wizard(self._row(second), destination='existing', order_id=order.id).action_confirm()
        self.assertIn(second, order.order_line.serial_ids.lot_id)

    def test_locked_quote_is_rejected(self):
        self._enable()
        lot = self._lot('QUOTE-LOCKED')
        order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.salesman.id})
        if 'locked' not in order._fields:
            self.skipTest('sale.order sin campo locked')
        order.locked = True
        wizard = self._wizard(self._row(lot), destination='existing', order_id=order.id)
        with self.assertRaises(UserError):
            wizard.action_confirm()
        self.assertFalse(order.order_line)

    def test_reservation_race_rolls_back(self):
        self._enable()
        lot = self._lot('QUOTE-RACE')
        row = self._row(lot)
        wizard = self._wizard(row, destination='new', partner_id=self.partner.id)
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        line = self.env['sale.order.line'].create({'order_id': order.id, 'product_id': self.product.id})
        self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': lot.id})
        orders = self.env['sale.order'].search_count([])
        lines = self.env['sale.order.line'].search_count([])
        with self.assertRaises(UserError):
            wizard.action_confirm()
        self.assertEqual(self.env['sale.order'].search_count([]), orders)
        self.assertEqual(self.env['sale.order.line'].search_count([]), lines)

    def test_failed_serial_validation_rolls_back_order_and_line(self):
        self._enable()
        product = self.env['product.product'].create({
            'name': 'Descontinuado sin precio', 'is_storable': True, 'tracking': 'serial',
            'product_state_id': self.env.ref('rms_product_state.state_discontinued').id,
        })
        self.params.set_param('rms_sale_unit_state.sell_discontinued', 'True')
        lot = self._lot('QUOTE-NO-PRICE', 'new', product)
        lot.custom_price = 0
        wizard = self._wizard(self._row(lot), destination='new', partner_id=self.partner.id)
        orders = self.env['sale.order'].search_count([])
        lines = self.env['sale.order.line'].search_count([])
        with self.assertRaises(ValidationError):
            wizard.action_confirm()
        self.assertEqual(self.env['sale.order'].search_count([]), orders)
        self.assertEqual(self.env['sale.order.line'].search_count([]), lines)

    def test_salesperson_flag_required(self):
        self.params.set_param('rms_unit_state_board.add_to_quote', 'True')
        lot = self._lot('QUOTE-FLAG')
        wizard = self._wizard(self._row(lot), destination='new', partner_id=self.partner.id)
        count = self.env['sale.order'].search_count([])
        with self.assertRaisesRegex(UserError, 'Los comerciales pueden elegir cajas'):
            wizard.action_confirm()
        self.assertEqual(self.env['sale.order'].search_count([]), count)

    def test_settings_and_uninstall(self):
        key = 'rms_unit_state_board.add_to_quote'
        self.params.search([('key', '=', key)]).unlink()
        settings_model = self.env['res.config.settings']
        self.assertFalse(settings_model.default_get(['rms_add_to_quote'])['rms_add_to_quote'])
        settings_model.create({}).execute()
        self.assertFalse(self.params.search([('key', '=', key)]))
        settings_model.create({'rms_add_to_quote': True}).execute()
        self.assertTrue(settings_model.default_get(['rms_add_to_quote'])['rms_add_to_quote'])
        settings_model.create({'rms_add_to_quote': False}).execute()
        self.assertFalse(settings_model.default_get(['rms_add_to_quote'])['rms_add_to_quote'])
        self.params.set_param(key, 'True')
        other_key = 'rms_sale_unit_state.salesperson_boxes'
        self.params.set_param(other_key, 'True')
        uninstall_hook(self.env)
        self.assertFalse(self.params.search([('key', '=', key)]))
        self.assertEqual(self.params.get_param(other_key), 'True')
