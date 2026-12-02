from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestDiscontinuedSales(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.params = cls.env['ir.config_parameter'].sudo()
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente cajas'})
        cls.discontinued = cls.env['product.state'].search([('code', '=', 'discontinued')], limit=1)
        cls.product = cls.env['product.product'].create({
            'name': 'Caja descontinuada', 'is_storable': True, 'tracking': 'serial',
            'list_price': 200, 'product_state_id': cls.discontinued.id,
        })
        cls.order = cls.env['sale.order'].create({'partner_id': cls.partner.id})
        cls.stock = cls.env['stock.warehouse'].search([
            ('company_id', '=', cls.env.company.id),
        ], limit=1).lot_stock_id
        cls.lot = cls._make_lot('CAJA-1', cls.product, 120)

    def setUp(self):
        super().setUp()
        for key in ('sell_discontinued', 'only_in_stock', 'safe_archive', 'custom_discounts'):
            self._set(key, False)
        self._set('discontinued_discount', 0)

    @classmethod
    def _make_lot(cls, name, product, price, state=None):
        return cls.env['stock.lot'].create({
            'name': name, 'product_id': product.id, 'company_id': cls.env.company.id,
            'product_state_id': (state or cls.env.ref('rms_product_state.state_new')).id,
            'custom_price': price,
        })

    def _set(self, key, value):
        self.params.set_param('rms_sale_unit_state.' + key, str(value))

    def _line(self, product=None, order=None):
        return self.env['sale.order.line'].create({
            'order_id': (order or self.order).id,
            'product_id': (product or self.product).id, 'product_uom_qty': 1,
        })

    def _serial(self, line, lot):
        return self.env['sale.order.line.serial'].create({
            'sale_order_line_id': line.id, 'lot_id': lot.id,
        })

    def _wizard(self, line, state='discontinued'):
        return self.env['sale.order.line.serial.selector.wizard'].create({
            'sale_order_line_id': line.id, 'state_code': state,
        })

    def _selection(self):
        return dict(self.env['sale.order.line.serial.selector.wizard'].fields_get(['state_code'])['state_code']['selection'])

    def _discount(self, line, value):
        self.assertAlmostEqual(line.discount, value)
        if 'discount1' in line._fields:
            self.assertEqual((line.discount1, line.discount2, line.discount3), (value, 0, 0))

    def _stock(self, lot):
        self.env['stock.quant']._update_available_quantity(lot.product_id, self.stock, 1, lot_id=lot)

    def test_disabled_rejects_new_and_has_two_options(self):
        self._set('sell_discontinued', False)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._serial(self._line(), self.lot)
        self.assertEqual(set(self._selection()), {'second_hand', 'ex_demo'})

    def test_price_discount_pricelist_and_update_prices(self):
        self._set('sell_discontinued', True)
        pricelist = self.env['product.pricelist'].create({
            'name': 'Tarifa con descuento', 'currency_id': self.env.company.currency_id.id,
        })
        self.env['product.pricelist.item'].create({
            'pricelist_id': pricelist.id, 'applied_on': '1_product',
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'compute_price': 'percentage', 'percent_price': 30,
        })
        self.order.pricelist_id = pricelist
        line = self._line()
        serial = self._serial(line, self.lot)
        self.assertEqual(serial.price_unit, 120)
        self.assertEqual((line.price_unit, line.technical_price_unit), (120, 120))
        self._discount(line, 0)
        self._set('discontinued_discount', 5)
        line._sync_serial_state_discount()
        self._discount(line, 5)
        second = self._make_lot('CAJA-2', self.product, 80)
        line.write({'product_uom_qty': 2, 'serial_ids': [(0, 0, {'lot_id': second.id})]})
        # Se comprueba lo que queda guardado: a mitad de la escritura el precio técnico
        # puede ir un paso por detrás hasta que se resuelven los recálculos pendientes.
        self.env.flush_all()
        self.assertEqual((line.price_unit, line.technical_price_unit), (100, 100))
        self._discount(line, 5)
        line.write({'product_uom_qty': 1, 'serial_ids': [(2, line.serial_ids.filtered(
            lambda rec: rec.lot_id == second).id)]})
        self.env.flush_all()
        self.assertEqual((line.price_unit, line.technical_price_unit), (120, 120))
        self.order.action_update_prices()
        line.invalidate_recordset()
        self.assertEqual((line.price_unit, line.technical_price_unit), (120, 120))
        self._discount(line, 5)
        serial.unlink()
        self.env.flush_all()
        self.assertEqual(line.price_unit, line.technical_price_unit)
        normal = self._line()
        normal._sync_serial_state_discount()
        self.env.flush_all()
        self.assertEqual((line.price_unit, line.technical_price_unit, line.discount),
                         (normal.price_unit, normal.technical_price_unit, normal.discount))

    def test_requires_price_and_discontinued_product(self):
        self._set('sell_discontinued', True)
        free = self._make_lot('SIN-PRECIO', self.product, 0)
        with self.assertRaisesRegex(ValidationError, 'Pon el precio de esta caja'), self.env.cr.savepoint():
            self._serial(self._line(), free)
        product = self.env['product.product'].create({'name': 'Producto nuevo', 'tracking': 'serial'})
        new = self._make_lot('NUEVO', product, 20)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._serial(self._line(product), new)

    def test_selector_reservation_defaults_and_confirm(self):
        self._set('sell_discontinued', True)
        line = self._line()
        self._serial(line, self.lot)
        other = self.env['sale.order'].create({'partner_id': self.partner.id})
        wizard = self._wizard(self._line(order=other))
        self.assertIn('discontinued', self._selection())
        candidate = next(c for c in wizard.lot_candidates if c['id'] == self.lot.id)
        self.assertTrue(candidate['reserved_by'])
        defaults = self.env['sale.order.line.serial.selector.wizard'].with_context(
            default_sale_order_line_id=line.id).default_get(['sale_order_line_id', 'state_code', 'lot_ids'])
        self.assertEqual(defaults['state_code'], 'discontinued')
        line.serial_ids.unlink()
        wizard.lot_ids = self.lot
        wizard.action_confirm()
        self.assertEqual(wizard.sale_order_line_id.serial_ids.price_unit, self.lot.custom_price)

    def test_delivery_reserves_selected_lot(self):
        self._set('sell_discontinued', True)
        other = self._make_lot('OTRA-CAJA', self.product, 100)
        self._stock(other)
        self._stock(self.lot)
        line = self._line()
        self._serial(line, self.lot)
        self.order.action_confirm()
        self.order.picking_ids.action_assign()
        moves = self.order.picking_ids.move_ids.filtered(lambda m: m.sale_line_id == line)
        self.assertEqual(moves.move_line_ids.lot_id, self.lot)

    def test_existing_used_states_unchanged(self):
        self._set('sell_discontinued', True)
        for code, price, discount in [('second_hand', 60, 10), ('ex_demo', 80, 0)]:
            with self.subTest(code=code):
                lot = self._make_lot(code, self.product, price, self.env.ref('rms_product_state.state_' + code))
                line = self._line()
                self._serial(line, lot)
                self.assertEqual(line.price_unit, price)
                self._discount(line, discount)

    def test_only_in_stock_toggle_and_serial_write(self):
        self._set('sell_discontinued', True)
        line = self._line()
        self._set('only_in_stock', False)
        self.assertIn(self.lot.id, [c['id'] for c in (self._wizard(line).lot_candidates or [])])
        self._set('only_in_stock', True)
        self.assertNotIn(self.lot.id, [c['id'] for c in (self._wizard(line).lot_candidates or [])])
        with self.assertRaisesRegex(ValidationError, 'Este equipo no está en el inventario'), self.env.cr.savepoint():
            self._serial(line, self.lot)
        self._stock(self.lot)
        self.assertIn(self.lot.id, [c['id'] for c in (self._wizard(line).lot_candidates or [])])
        serial = self._serial(line, self.lot)
        empty = self._make_lot('SIN-STOCK', self.product, 50)
        with self.assertRaisesRegex(ValidationError, 'Este equipo no está en el inventario'), self.env.cr.savepoint():
            serial.write({'lot_id': empty.id})
        for code in ('second_hand', 'ex_demo'):
            with self.subTest(state=code):
                lot = self._make_lot('STOCK-' + code, self.product, 20,
                                     self.env.ref('rms_product_state.state_' + code))
                wizard = self._wizard(self._line(), code)
                self.assertNotIn(lot.id, [c['id'] for c in (wizard.lot_candidates or [])])
                self._stock(lot)
                wizard.invalidate_recordset(['lot_candidates'])
                self.assertIn(lot.id, [c['id'] for c in (wizard.lot_candidates or [])])

    def test_safe_archive_off_and_on(self):
        template = self.product.product_tmpl_id
        self._set('safe_archive', False)
        self.env['product.template']._cron_archive_discontinued_products()
        self.assertFalse(template.active)
        template.active = True
        self._set('safe_archive', True)
        self.env['product.template']._cron_archive_discontinued_products()
        self.assertTrue(template.active)
        supplier = self.env.ref('stock.stock_location_suppliers')
        customer = self.env.ref('stock.stock_location_customers')
        for source, destination in ((supplier, self.stock), (self.stock, customer)):
            move = self.env['stock.move'].create({
                'product_id': self.product.id, 'product_uom_qty': 1,
                'product_uom': self.product.uom_id.id, 'location_id': source.id,
                'location_dest_id': destination.id, 'company_id': self.env.company.id,
            })
            move._action_confirm()
            move.move_line_ids.unlink()
            self.env['stock.move.line'].create({
                'move_id': move.id, 'product_id': self.product.id,
                'product_uom_id': self.product.uom_id.id, 'quantity': 1,
                'location_id': source.id, 'location_dest_id': destination.id,
                'company_id': self.env.company.id, 'lot_id': self.lot.id,
            })
            move.picked = True
            move._action_done()
            self.assertEqual(move.state, 'done')
        self.assertEqual(self.product.qty_available, 0)
        self._set('sell_discontinued', True)
        serial = self._serial(self._line(), self.lot)
        self.env['product.template']._cron_archive_discontinued_products()
        self.assertTrue(template.active)
        serial.unlink()
        self.env['product.template']._cron_archive_discontinued_products()
        self.assertFalse(template.active)

    def test_settings_and_uninstall(self):
        from odoo.addons.rms_sale_unit_state import uninstall_hook

        keys = ['sell_discontinued', 'discontinued_discount', 'only_in_stock', 'safe_archive']
        full = ['rms_sale_unit_state.' + key for key in keys]
        self.params.search([('key', 'in', full)]).unlink()
        self.env['res.config.settings'].create({}).execute()
        self.assertFalse(self.params.search([('key', 'in', full)]))
        for key in full:
            self.params.set_param(key, '0')
        self.env['res.config.settings'].create({}).execute()
        self.assertEqual(self.params.get_param(full[1]), '0')
        self.params.set_param('rms_sale_unit_state_test.keep', 'yes')
        uninstall_hook(self.env)
        self.assertFalse(self.params.search([('key', 'in', full)]))
        self.assertEqual(self.params.get_param('rms_sale_unit_state_test.keep'), 'yes')
