from odoo.exceptions import AccessError, UserError, ValidationError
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

    def _selection(self, line=None):
        Wizard = self.env['sale.order.line.serial.selector.wizard']
        options = dict(Wizard.fields_get(['state_code'])['state_code']['selection'])
        if line:
            # Igual que el widget del navegador: oculta «Descontinuado» según el campo calculado.
            wizard = Wizard.new({'sale_order_line_id': line.id})
            if not wizard.rms_product_discontinued:
                options.pop('discontinued', None)
        return options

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

    def test_discontinued_box_label(self):
        self._set('sell_discontinued', True)
        line = self._line()
        self._serial(line, self.lot)
        self.assertEqual(line.rms_serial_label, 'Descontinuado · CAJA-1')
        self.assertEqual(line.rms_serial_title, 'CAJA-1')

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
        self.assertIn('discontinued', self._selection(wizard.sale_order_line_id))
        candidate = next(c for c in (wizard.lot_candidates or []) if c['id'] == self.lot.id)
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
        for code, price, discount in [('second_hand', 60, 10), ('ex_demo', 80, 10)]:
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
        self.params.set_param('rms_sale_unit_state.extra_key', 'yes')
        self.params.set_param('rms_sale_unit_state_test.keep', 'yes')
        self.env['res.config.settings'].create({}).execute()
        self.assertEqual([self.params.get_param(key) for key in full], ['0'] * 4)
        uninstall_hook(self.env)
        self.assertFalse(self.params.search([('key', '=like', 'rms_sale_unit_state.%')]))
        self.assertEqual(self.params.get_param('rms_sale_unit_state_test.keep'), 'yes')

    def test_effective_states_cannot_be_mixed(self):
        self._set('sell_discontinued', True)
        demo = self._make_lot('DEMO-MEZCLA', self.product, 80,
                              self.env.ref('rms_product_state.state_ex_demo'))
        other_box = self._make_lot('CAJA-MEZCLA', self.product, 90)
        line = self._line()
        serial = self._serial(line, self.lot)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._serial(line, demo)
        other_line = self._line()
        demo_serial = self._serial(other_line, demo)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            demo_serial.write({'sale_order_line_id': line.id})
        demo2 = self._make_lot('DEMO-MEZCLA-2', self.product, 85,
                               self.env.ref('rms_product_state.state_ex_demo'))
        other_line.write({'product_uom_qty': 2, 'serial_ids': [(0, 0, {'lot_id': demo2.id})]})
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            demo_serial.write({'lot_id': other_box.id})
        # La validación explícita de la línea también debe detectar una mezcla
        # preexistente, incluso si se hubiese insertado por una vía externa.
        self.env.cr.execute('UPDATE sale_order_line_serial SET sale_order_line_id = %s WHERE id = %s',
                            (line.id, demo_serial.id))
        self.env.cr.execute('UPDATE sale_order_line SET product_uom_qty = 2 WHERE id = %s', (line.id,))
        (line | other_line).invalidate_recordset(['serial_ids', 'product_uom_qty'])
        demo_serial.invalidate_recordset(['sale_order_line_id'])
        with self.assertRaises(ValidationError):
            line._check_serial_ids_consistency()

    def test_box_price_checked_on_write(self):
        self._set('sell_discontinued', True)
        serial = self._serial(self._line(), self.lot)
        free = self._make_lot('CAJA-SIN-PRECIO-CAMBIO', self.product, 0)
        with self.assertRaisesRegex(ValidationError, 'Pon el precio de esta caja'), self.env.cr.savepoint():
            serial.write({'lot_id': free.id})
        with self.assertRaisesRegex(ValidationError, 'Pon el precio de esta caja'), self.env.cr.savepoint():
            serial.write({'price_unit': 0})
        # El base sustituye el precio por custom_price si el comercial lo tiene bloqueado.
        from unittest.mock import patch
        with patch.object(type(serial), '_lock_prices', return_value=True):
            with self.assertRaisesRegex(ValidationError, 'Pon el precio de esta caja'), self.env.cr.savepoint():
                serial.write({'lot_id': free.id})

    def test_only_in_stock_ignores_unrelated_write(self):
        self._set('sell_discontinued', True)
        self._set('only_in_stock', True)
        self._stock(self.lot)
        serial = self._serial(self._line(), self.lot)
        self.env['stock.quant']._update_available_quantity(self.product, self.stock, -1, lot_id=self.lot)
        serial.write({'price_unit': 110})
        self.assertEqual(serial.price_unit, 110)
        serial.write({'lot_id': self.lot.id})  # no ha cambiado realmente
        empty = self._make_lot('OTRA-SIN-STOCK', self.product, 45)
        with self.assertRaisesRegex(ValidationError, 'Este equipo no está en el inventario'), self.env.cr.savepoint():
            serial.write({'lot_id': empty.id})

    def test_stock_validation_groups_lots_per_company(self):
        from unittest.mock import patch
        from odoo.addons.rms_sale_unit_state.models import stock_availability

        self._set('sell_discontinued', True)
        self._set('only_in_stock', True)
        lots = self.lot
        for number in range(4):
            lots |= self._make_lot('LOTE-AGRUPADO-%s' % number, self.product, 50)
        for lot in lots:
            self._stock(lot)
        lines = [self._line() for _lot in lots]
        vals = [{'sale_order_line_id': line.id, 'lot_id': lot.id} for line, lot in zip(lines, lots)]
        original = stock_availability._lots_in_stock
        with patch.object(stock_availability, '_lots_in_stock', wraps=original) as check:
            self.env['sale.order.line.serial'].create(vals)
        self.assertEqual(check.call_count, 1)

    def test_archive_protection_queries_are_grouped(self):
        from unittest.mock import patch
        from odoo.sql_db import Cursor

        self._set('safe_archive', True)
        products = self.env['product.product'].create([{
            'name': 'Agrupado %s' % number, 'is_storable': True,
            'product_state_id': self.discontinued.id,
        } for number in range(25)])
        templates = products.product_tmpl_id
        templates[5:].active = False
        # Las protecciones se calculan una vez por tanda de productos (no por producto).
        Template = type(self.env['product.template'])
        original = Template._rms_archive_protection_sets
        calls = []

        def counted(records):
            calls.append(len(records))
            return original(records)

        with patch.object(Template, '_rms_archive_protection_sets', counted):
            self.env['product.template']._cron_archive_discontinued_products()
            five = len(calls)
            templates[5:].active = True
            calls.clear()
            self.env['product.template']._cron_archive_discontinued_products()
            twenty_five = len(calls)
        self.assertGreater(five, 0, 'No se ha calculado ninguna protección')
        self.assertEqual(twenty_five, five, (five, twenty_five))
        self.assertTrue(all(templates.mapped('active')), 'Sin movimientos no se archiva')

    def test_computes_skip_sync_when_flags_off(self):
        from unittest.mock import patch
        self._set('sell_discontinued', True)
        line = self._line()
        self._serial(line, self.lot)
        self._set('sell_discontinued', False)
        with patch.object(type(line), '_sync_serial_state_discount', autospec=True) as sync:
            line._compute_discount()
            if 'discount1' in line._fields:
                line._compute_discount1()
        sync.assert_not_called()

    def test_quantity_change_sync_is_bounded(self):
        from unittest.mock import patch
        self._set('sell_discontinued', True)
        line = self._line()
        self._serial(line, self.lot)
        original = type(line)._sync_serial_state_discount
        calls = []

        def counted(records):
            calls.append(records.ids)
            return original(records)

        with patch.object(type(line), '_sync_serial_state_discount', counted):
            # Una cantidad distinta activaría la restricción de número de series;
            # se devuelve al valor válido dentro de la misma escritura de series.
            second = self._make_lot('CAJA-CONTADOR', self.product, 60)
            line.write({'product_uom_qty': 2, 'serial_ids': [(0, 0, {'lot_id': second.id})]})
            self.env.flush_all()
        self.assertGreater(len(calls), 0)
        self.assertLessEqual(len(calls), 12, 'Sincronizaciones: %s' % len(calls))

    def test_salesperson_can_select_and_add_box(self):
        from odoo.tests.common import new_test_user
        self._set('sell_discontinued', True)
        salesman = new_test_user(self.env, login='rms_box_salesperson',
                                 groups='base.group_user,sales_team.group_sale_salesman,stock.group_stock_user')
        # El selector de rms_product_state busca en stock.lot con los permisos del usuario: hoy
        # un comercial necesita Inventario/Usuario para usarlo (limitación del módulo base).
        self.order.user_id = salesman
        line = self._line()
        line = line.with_user(salesman)
        action = line.action_open_serial_selector()
        self.assertEqual(action['res_model'], 'sale.order.line.serial.selector.wizard')
        wizard = self.env[action['res_model']].with_user(salesman).create({
            'sale_order_line_id': line.id, 'state_code': 'discontinued',
        })
        self.assertIn(self.lot.id, [candidate['id'] for candidate in (wizard.lot_candidates or [])])
        serial = self.env['sale.order.line.serial'].with_user(salesman).create({
            'sale_order_line_id': line.id, 'lot_id': self.lot.id,
        })
        self.env.flush_all()
        self.assertEqual(serial.price_unit, self.lot.custom_price)
        self.assertEqual(line.price_unit, self.lot.custom_price)

    def test_selector_options_and_rpc_validation(self):
        self._set('sell_discontinued', True)
        line = self._line()
        normal = self.env['product.product'].create({'name': 'Normal'})
        normal_line = self._line(normal)
        self.assertIn('discontinued', self._selection(line))
        self.assertNotIn('discontinued', self._selection(normal_line))
        defaults = self.env['sale.order.line.serial.selector.wizard'].with_context(
            default_sale_order_line_id=line.id).default_get(['sale_order_line_id', 'state_code'])
        self.assertEqual(defaults['state_code'], 'discontinued')
        with self.assertRaisesRegex(UserError, 'solo está disponible'), self.env.cr.savepoint():
            self._wizard(normal_line)
        self._set('sell_discontinued', False)
        self.assertNotIn('discontinued', self._selection(line))

    def test_resolve_selector_line_position(self):
        from odoo.tests.common import new_test_user
        first = self._line()
        second_product = self.env['product.product'].create({'name': 'Otro producto'})
        second = self._line(second_product)
        self.assertEqual(self.order.rms_line_for_selector(0, self.product.id), first.id)
        self.assertEqual(self.order.rms_line_for_selector(1, second_product.id), second.id)
        duplicate = self._line()
        self.assertFalse(self.order.rms_line_for_selector(0, self.product.id))
        duplicate.unlink()
        self.assertFalse(self.order.rms_line_for_selector(2, self.product.id))
        self.assertFalse(self.order.rms_line_for_selector(0, self.product.id + 999999))
        user = new_test_user(self.env, login='selector_no_sale_access', groups='base.group_user')
        with self.assertRaises(AccessError):
            self.order.with_user(user).rms_line_for_selector(0, self.product.id)

    def test_selector_product_label_is_spanish(self):
        from lxml import etree
        wizard = self.env['sale.order.line.serial.selector.wizard']
        view = self.env.ref('rms_product_state.view_sale_order_line_serial_selector_wizard_form')
        arch = etree.fromstring(wizard.get_view(view_id=view.id, view_type='form')['arch'])
        self.assertEqual(arch.xpath("//field[@name='product_id']")[0].get('string'), 'Producto')
