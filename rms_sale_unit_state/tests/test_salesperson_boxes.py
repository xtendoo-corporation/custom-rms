from odoo.exceptions import AccessError, UserError, ValidationError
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

    def test_reserved_box_error_hides_orders_the_user_cannot_read(self):
        other_order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.other.id})
        other_line = self.env['sale.order.line'].create({'order_id': other_order.id, 'product_id': self.product.id})
        self.env['sale.order.line.serial'].create({'sale_order_line_id': other_line.id, 'lot_id': self.lot.id})
        Serial = self.env['sale.order.line.serial']
        vals = {'sale_order_line_id': self.line.id, 'lot_id': self.lot.id}
        # Apagado: se conserva el mensaje del módulo base.
        with self.assertRaises(ValidationError) as base, self.env.cr.savepoint():
            Serial.create(vals)
        self.assertIn(other_order.name, str(base.exception))
        self._enable()
        # Comercial por el camino elevado: no ve el nombre del presupuesto ajeno.
        with self.assertRaises(ValidationError) as elevated, self.env.cr.savepoint():
            self._create()
        self.assertIn('ya está asignado', str(elevated.exception))
        self.assertNotIn(other_order.name, str(elevated.exception))
        # Usuario con inventario por el camino ordinario: misma exclusión y mismo mensaje sin nombres.
        self.order.user_id = self.stock_user
        with self.assertRaises(ValidationError) as ordinary, self.env.cr.savepoint():
            Serial.with_user(self.stock_user).create(vals)
        self.assertIn('ya está asignado', str(ordinary.exception))
        self.assertNotIn(other_order.name, str(ordinary.exception))
        # Quien sí puede leer el otro presupuesto sigue viendo su nombre.
        with self.assertRaises(ValidationError) as full, self.env.cr.savepoint():
            Serial.create(vals)
        self.assertIn(other_order.name, str(full.exception))
        # Cambiar la caja de una serie existente también pasa por la comprobación.
        free = self.lot.copy({'name': 'COMERCIAL-002'})
        serial = Serial.with_user(self.stock_user).create(dict(vals, lot_id=free.id))
        with self.assertRaisesRegex(ValidationError, 'ya está asignado'), self.env.cr.savepoint():
            serial.write({'lot_id': self.lot.id})

    def test_cancelled_order_cannot_bring_back_a_reserved_box(self):
        Serial = self.env['sale.order.line.serial']
        old_order = self.env['sale.order'].create({'partner_id': self.partner.id})
        old_line = self.env['sale.order.line'].create({'order_id': old_order.id, 'product_id': self.product.id})
        old_serial = Serial.create({'sale_order_line_id': old_line.id, 'lot_id': self.lot.id})
        old_order.action_cancel()
        self.assertEqual(old_order.state, 'cancel')
        # Cancelado el primero, la caja queda libre y la toma otro presupuesto.
        Serial.create({'sale_order_line_id': self.line.id, 'lot_id': self.lot.id})
        with self.assertRaisesRegex(ValidationError, 'ya está asignado'), self.env.cr.savepoint():
            old_order.action_draft()
        third = self.env['sale.order'].create({'partner_id': self.partner.id})
        third_line = self.env['sale.order.line'].create({'order_id': third.id, 'product_id': self.product.id})
        with self.assertRaisesRegex(ValidationError, 'ya está asignado'), self.env.cr.savepoint():
            old_serial.write({'sale_order_line_id': third_line.id})
        # Si la caja vuelve a estar libre, el pedido cancelado sí se puede reactivar.
        self.line.serial_ids.unlink()
        old_order.action_draft()
        self.assertEqual(old_order.state, 'draft')

    def test_serial_label_single_multiple_and_without_lot_access(self):
        self._enable()
        self._create()
        line = self.line.with_user(self.salesman)
        self.assertEqual(line.rms_serial_label, '2ª Mano · COMERCIAL-001')
        self.assertEqual(line.rms_serial_title, 'COMERCIAL-001')
        second = self.lot.copy({'name': 'COMERCIAL-002'})
        line.write({'product_uom_qty': 2, 'serial_ids': [(0, 0, {'lot_id': second.id})]})
        self.assertEqual(line.rms_serial_label, '2ª Mano · 2 cajas')
        self.assertIn('COMERCIAL-001', line.rms_serial_title)
        self.assertIn('COMERCIAL-002', line.rms_serial_title)

    def test_candidate_reservation_shows_only_readable_orders(self):
        self._enable()
        own_order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.salesman.id})
        own_line = self.env['sale.order.line'].create({'order_id': own_order.id, 'product_id': self.product.id})
        self.env['sale.order.line.serial'].create({'sale_order_line_id': own_line.id, 'lot_id': self.lot.id})
        candidate = next(c for c in (self._wizard().lot_candidates or []) if c['id'] == self.lot.id)
        self.assertEqual(candidate['reserved_by'], 'en tu presupuesto ' + own_order.name)
        self.assertTrue(candidate['reserved_in_order'])
        own_order.user_id = self.other
        candidate = next(c for c in (self._wizard().lot_candidates or []) if c['id'] == self.lot.id)
        self.assertNotIn(own_order.name, candidate['reserved_by'])
        self.assertFalse(candidate.get('reserved_in_order'))
        candidate = next(c for c in (self._wizard().with_user(self.env.ref('base.user_admin')).lot_candidates or []) if c['id'] == self.lot.id)
        self.assertEqual(candidate['reserved_by'], 'en el presupuesto ' + own_order.name)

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

    def test_selector_rejects_mutating_lot_commands_and_extra_fields(self):
        self._enable()
        wizard = self._wizard()
        for command in ((1, self.lot.id, {'custom_price': 1}), (2, self.lot.id, 0)):
            for operation in ('create', 'write', 'web_save'):
                with self.subTest(command=command[0], operation=operation):
                    with self.assertRaises(AccessError), self.env.cr.savepoint():
                        vals = {'lot_ids': [command]}
                        if operation == 'create':
                            self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman).create(
                                dict(vals, sale_order_line_id=self.line.id, state_code='second_hand'))
                        elif operation == 'write':
                            wizard.write(vals)
                        else:
                            wizard.web_save(vals, {'state_code': {}, 'lot_ids': {}})
                    self.lot.invalidate_recordset()
                    self.assertTrue(self.lot.exists())
                    self.assertEqual(self.lot.custom_price, 125)
        for operation in ('create', 'write', 'web_save'):
            with self.subTest(operation=operation):
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    if operation == 'create':
                        self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman).create({
                            'sale_order_line_id': self.line.id, 'state_code': 'second_hand', 'product_id': self.product.id})
                    elif operation == 'write':
                        wizard.write({'product_id': self.product.id})
                    else:
                        wizard.web_save({'product_id': self.product.id}, {'state_code': {}})

    def test_selector_rejects_wrong_product_and_state(self):
        self._enable()
        other_product = self.env['product.product'].create({'name': 'Otro producto', 'tracking': 'serial'})
        wrong_product = self.env['stock.lot'].create({
            'name': 'OTRO-PRODUCTO', 'product_id': other_product.id, 'company_id': self.env.company.id,
            'product_state_id': self.env.ref('rms_product_state.state_second_hand').id, 'custom_price': 50})
        wrong_state = self.env['stock.lot'].create({
            'name': 'ESTADO-NO-PERMITIDO', 'product_id': self.product.id, 'company_id': self.env.company.id,
            'product_state_id': self.env.ref('rms_product_state.state_discontinued').id, 'custom_price': 50})
        wizard = self._wizard()
        for lot in (wrong_product, wrong_state):
            with self.subTest(lot=lot.name):
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    wizard.write({'lot_ids': [(4, lot.id)]})
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    self._create(lot=lot)

    def test_selector_web_read_does_not_disclose_lot_fields(self):
        self._enable()
        wizard = self._wizard()
        wizard.write({'lot_ids': [(4, self.lot.id)]})
        row = wizard.web_read({'lot_ids': {'fields': {'custom_price': {}, 'note': {}}},
                               'lot_candidates': {}})[0]
        for lot in row['lot_ids']:
            self.assertLessEqual(set(lot), {'id', 'display_name'})
        for candidate in (row['lot_candidates'] or []):
            self.assertLessEqual(set(candidate), {'id', 'name', 'location', 'reserved_by', 'reserved_in_order'})

    def test_serial_create_rejects_context_defaults_and_forces_price(self):
        self._enable()
        model = self.env['sale.order.line.serial'].with_user(self.salesman).with_context(
            default_lot_id=self.lot.id, default_sale_order_line_id=self.line.id, default_price_unit=1)
        for vals in ({}, {'sale_order_line_id': self.line.id}, {'lot_id': self.lot.id}):
            with self.subTest(vals=vals):
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    model.create(vals)
        serial = model.create({'sale_order_line_id': self.line.id, 'lot_id': self.lot.id, 'price_unit': 1})
        self.assertEqual(serial.price_unit, self.lot.custom_price)

    def test_serial_write_cannot_move_or_take_reserved_lot(self):
        self._enable()
        serial = self._create()
        other_order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.salesman.id})
        other_line = self.env['sale.order.line'].create({'order_id': other_order.id, 'product_id': self.product.id})
        other_lot = self.lot.copy({'name': 'RESERVADA-OTRO-PEDIDO'})
        self.env['sale.order.line.serial'].create({'sale_order_line_id': other_line.id, 'lot_id': other_lot.id})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            serial.write({'sale_order_line_id': other_line.id})
        with self.assertRaisesRegex(ValidationError, 'ya está asignado'), self.env.cr.savepoint():
            serial.write({'lot_id': other_lot.id})
        self.assertEqual(serial.lot_id.id, self.lot.id)

    def test_closed_or_locked_order_rejects_all_box_changes(self):
        self._enable()
        serial = self._create()
        wizard = self._wizard()
        wizard.write({'lot_ids': [(4, self.lot.id)]})
        states = [('state', 'sale')]
        if 'locked' in self.order._fields:
            states.append(('locked', True))
        for field, value in states:
            with self.subTest(field=field):
                with self.env.cr.savepoint():
                    self.order.write({field: value})
                    for operation in (
                        lambda: self._create(), lambda: serial.write({'price_unit': 1}), serial.unlink,
                        wizard.action_confirm, wizard.action_clear,
                    ):
                        with self.assertRaisesRegex(UserError, 'Solo se pueden cambiar las cajas'), self.env.cr.savepoint():
                            operation()
                    self.order.write({field: False if field == 'locked' else 'draft'})

    def test_selector_rejects_other_company_even_without_stock_filter(self):
        self._enable()
        company = self.env['res.company'].create({'name': 'Empresa ajena cajas'})
        lot = self.env['stock.lot'].create({
            'name': 'CAJA-OTRA-EMPRESA', 'product_id': self.product.id, 'company_id': company.id,
            'product_state_id': self.env.ref('rms_product_state.state_second_hand').id, 'custom_price': 125})
        wizard = self._wizard()
        self.assertNotIn(lot.id, [c['id'] for c in (wizard.lot_candidates or [])])
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            wizard.write({'lot_ids': [(4, lot.id)]})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self._create(lot=lot)

    def test_settings(self):
        settings = self.env['res.config.settings'].create({'rms_salesperson_boxes': True})
        settings.set_values()
        self.assertTrue(self.env['res.config.settings'].create({}).get_values()['rms_salesperson_boxes'])
