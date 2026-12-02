from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestSalespersonBoxes(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.salesman = new_test_user(cls.env, login='boxes_pure', groups='base.group_user,sales_team.group_sale_salesman')
        cls.other = new_test_user(cls.env, login='boxes_other', groups='base.group_user,sales_team.group_sale_salesman')
        cls.stock_user = new_test_user(cls.env, login='boxes_stock', groups='sales_team.group_sale_salesman,stock.group_stock_user')
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente cajas comercial'})
        cls.product = cls.env['product.product'].create({'name': 'Equipo comercial', 'tracking': 'serial'})
        cls.lot = cls.env['stock.lot'].create({
            'name': 'COMERCIAL-001', 'product_id': cls.product.id, 'company_id': cls.env.company.id,
            'product_state_id': cls.env.ref('rms_product_state.state_second_hand').id, 'custom_price': 125,
        })
        cls.order = cls.env['sale.order'].create({'partner_id': cls.partner.id, 'user_id': cls.salesman.id})
        cls.line = cls.env['sale.order.line'].create({'order_id': cls.order.id, 'product_id': cls.product.id})

    def setUp(self):
        super().setUp()
        self.params = self.env['ir.config_parameter'].sudo()
        for flag in ('salesperson_boxes', 'sell_discontinued', 'only_in_stock', 'custom_discounts'):
            self.params.set_param('rms_sale_unit_state.' + flag, 'False')
        with self.assertRaises(AccessError):
            self.env['stock.lot'].with_user(self.salesman).check_access('read')

    def _enable(self, key='salesperson_boxes'):
        self.params.set_param('rms_sale_unit_state.' + key, 'True')

    def _wizard(self, line=None):
        return self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman).create({
            'sale_order_line_id': (line or self.line).id, 'state_code': 'second_hand',
        })

    def _create(self, line=None, lot=None, **extra):
        return self.env['sale.order.line.serial'].with_user(self.salesman).create(dict(
            sale_order_line_id=(line or self.line).id, lot_id=(lot or self.lot).id, **extra))

    def test_disabled_keeps_access_errors(self):
        wizard = self._wizard()
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            wizard.write({'lot_ids': [(6, 0, self.lot.ids)]})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman).create({
                'sale_order_line_id': self.line.id, 'state_code': 'second_hand',
                'lot_ids': [(6, 0, self.lot.ids)],
            })
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self._wizard().lot_candidates
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self._create()

    def test_selector_price_discount_read_and_cancel(self):
        self._enable()
        model = self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman).with_context(
            default_sale_order_line_id=self.line.id)
        defaults = model.default_get(['sale_order_line_id', 'state_code', 'lot_ids'])
        self.assertEqual(defaults['sale_order_line_id'], self.line.id)
        wizard = model.create({'state_code': 'second_hand'})
        with_lots = model.create({'state_code': 'second_hand', 'lot_ids': [(6, 0, self.lot.ids)]})
        self.assertEqual(with_lots.lot_ids.ids, self.lot.ids)
        specification = {'state_code': {}, 'lot_candidates': {}, 'lot_ids': {}}
        self.assertEqual(with_lots.web_read(specification)[0]['lot_ids'], self.lot.ids)
        model.onchange({'sale_order_line_id': self.line.id, 'state_code': 'second_hand',
                        'lot_ids': [(6, 0, self.lot.ids)]}, ['state_code'],
                       dict(specification, sale_order_line_id={}))
        self.assertIn(self.lot.id, [candidate['id'] for candidate in (wizard.lot_candidates or [])])
        wizard.write({'lot_ids': [(6, 0, self.lot.ids)]})
        self.assertEqual(wizard.web_read(specification)[0]['lot_ids'], self.lot.ids)
        wizard.web_save({'lot_ids': [(6, 0, self.lot.ids)]}, specification)
        wizard.action_confirm()
        line = self.line.with_user(self.salesman)
        self.assertEqual(line.serial_ids.price_unit, 125)
        self.assertEqual(line.price_unit, 125)
        # Con el triple descuento de OCA el 10 % se guarda como 9,999999999999998.
        self.assertAlmostEqual(line.discount, 10, places=6)
        self.assertEqual(line.serial_count, 1)
        self.assertTrue(line.serial_state_name)
        self.assertTrue(line.serial_ids[0].product_state_id)
        clear = model.create({'state_code': 'second_hand'})
        clear.action_clear()
        self.assertFalse(line.serial_ids)
        self.order.with_user(self.salesman).action_cancel()

    def test_forces_price_and_checks_write_access(self):
        self._enable()
        serial = self._create(price_unit=1)
        self.assertEqual(serial.price_unit, 125)
        serial.write({'price_unit': 1})
        self.assertEqual(serial.price_unit, 125)
        other_order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.other.id})
        other_line = self.env['sale.order.line'].create({'order_id': other_order.id, 'product_id': self.product.id})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self._create(line=other_line)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            serial.write({'sale_order_line_id': other_line.id})

    def test_reservation_and_missing_price(self):
        self._enable()
        other_order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.other.id})
        other_line = self.env['sale.order.line'].create({'order_id': other_order.id, 'product_id': self.product.id})
        self.env['sale.order.line.serial'].create({'sale_order_line_id': other_line.id, 'lot_id': self.lot.id})
        with self.assertRaisesRegex(ValidationError, 'ya está asignado'), self.env.cr.savepoint():
            self._create()
        self._enable('sell_discontinued')
        product = self.env['product.product'].create({'name': 'Caja sin precio', 'tracking': 'serial',
            'product_state_id': self.env.ref('rms_product_state.state_discontinued').id})
        lot = self.env['stock.lot'].create({'name': 'SIN-PRECIO-COMERCIAL', 'product_id': product.id,
            'company_id': self.env.company.id, 'custom_price': 0})
        line = self.env['sale.order.line'].create({'order_id': self.order.id, 'product_id': product.id})
        with self.assertRaisesRegex(ValidationError, 'Pon el precio'), self.env.cr.savepoint():
            self._create(line=line, lot=lot, price_unit=1)

    def test_inventory_user_uses_normal_path(self):
        self._enable()
        self.order.user_id = self.stock_user
        serial = self.env['sale.order.line.serial'].with_user(self.stock_user).create({
            'sale_order_line_id': self.line.id, 'lot_id': self.lot.id, 'price_unit': 9,
        })
        self.assertEqual(serial.price_unit, 9)

    def test_discontinued_selector_and_stock_filter(self):
        self._enable()
        self._enable('sell_discontinued')
        self._enable('only_in_stock')
        product = self.env['product.product'].create({'name': 'Caja descontinuada comercial', 'tracking': 'serial',
            'is_storable': True, 'product_state_id': self.env.ref('rms_product_state.state_discontinued').id})
        lot = self.env['stock.lot'].create({'name': 'DISCONTINUADA-COMERCIAL', 'product_id': product.id,
            'company_id': self.env.company.id, 'custom_price': 80})
        line = self.env['sale.order.line'].create({'order_id': self.order.id, 'product_id': product.id})
        wizard = self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman).create({
            'sale_order_line_id': line.id, 'state_code': 'discontinued'})
        self.assertNotIn(lot.id, [c['id'] for c in (wizard.lot_candidates or [])])
        with self.assertRaisesRegex(ValidationError, 'no está en el inventario'), self.env.cr.savepoint():
            self._create(line=line, lot=lot)
        location = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1).lot_stock_id
        self.env['stock.quant']._update_available_quantity(product, location, 1, lot_id=lot)
        wizard.invalidate_recordset(['lot_candidates'])
        self.assertIn(lot.id, [c['id'] for c in (wizard.lot_candidates or [])])
        self._create(line=line, lot=lot)
        defaults = self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman).with_context(
            default_sale_order_line_id=line.id).default_get(['sale_order_line_id', 'state_code', 'lot_ids'])
        self.assertEqual(defaults['state_code'], 'discontinued')

    def test_settings(self):
        settings = self.env['res.config.settings'].create({'rms_salesperson_boxes': True})
        settings.set_values()
        self.assertTrue(self.env['res.config.settings'].create({}).get_values()['rms_salesperson_boxes'])
