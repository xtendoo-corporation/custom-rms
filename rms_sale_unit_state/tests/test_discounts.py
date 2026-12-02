from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestSaleUnitStateDiscounts(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente de prueba'})
        cls.product = cls.env['product.template'].create({
            'name': 'Producto con serie', 'list_price': 100.0, 'tracking': 'serial',
        }).product_variant_id
        cls.order = cls.env['sale.order'].create({'partner_id': cls.partner.id})
        cls.lot_second_hand = cls.env['stock.lot'].create({
            'name': 'SERIE-SEGUNDA-MANO', 'product_id': cls.product.id,
            'product_state_id': cls.env.ref('rms_product_state.state_second_hand').id,
            'custom_price': 60.0, 'company_id': cls.env.company.id,
        })
        cls.lot_ex_demo = cls.env['stock.lot'].create({
            'name': 'SERIE-EX-DEMO', 'product_id': cls.product.id,
            'product_state_id': cls.env.ref('rms_product_state.state_ex_demo').id,
            'custom_price': 80.0, 'company_id': cls.env.company.id,
        })

    def _configure(self, enabled, second_hand=15.0, ex_demo=5.0):
        self.env['res.config.settings'].create({
            'rms_custom_discounts': enabled,
            'rms_second_hand_discount': second_hand,
            'rms_ex_demo_discount': ex_demo,
        }).execute()

    def _line(self, lot=None):
        line = self.env['sale.order.line'].create({
            'order_id': self.order.id, 'product_id': self.product.id,
            'product_uom_qty': 1,
        })
        if lot:
            self.env['sale.order.line.serial'].create({
                'sale_order_line_id': line.id, 'lot_id': lot.id,
            })
        return line

    def _assert_discount(self, line, expected):
        self.assertAlmostEqual(line.discount, expected)
        if 'discount1' in line._fields:
            self.assertAlmostEqual(line.discount1, expected)
            self.assertAlmostEqual(line.discount2, 0.0)
            self.assertAlmostEqual(line.discount3, 0.0)

    def test_disabled_uses_base_discounts(self):
        self._configure(False)
        self._assert_discount(self._line(self.lot_second_hand), 10.0)
        self._assert_discount(self._line(self.lot_ex_demo), 0.0)

    def test_enabled_uses_configured_discounts_and_serial_prices(self):
        self._configure(True)
        second_hand = self._line(self.lot_second_hand)
        ex_demo = self._line(self.lot_ex_demo)
        self._assert_discount(second_hand, 15.0)
        self._assert_discount(ex_demo, 5.0)
        self.assertAlmostEqual(second_hand.price_unit, 60.0)
        self.assertAlmostEqual(ex_demo.price_unit, 80.0)

    def test_removing_serial_restores_pricelist_discount(self):
        self._configure(True)
        normal = self._line()
        normal._sync_serial_state_discount()
        expected = normal.discount
        line = self._line(self.lot_second_hand)
        self._assert_discount(line, 15.0)
        line.serial_ids.unlink()
        self.assertAlmostEqual(line.discount, expected)
        self.assertAlmostEqual(line.price_unit, normal.price_unit)
        if 'discount1' in line._fields:
            self.assertEqual((line.discount1, line.discount2, line.discount3),
                             (normal.discount1, normal.discount2, normal.discount3))

    def test_normal_line_is_not_overwritten(self):
        self._configure(True)
        line = self._line()
        line._sync_serial_state_discount()
        expected = (line.price_unit, line.discount)
        line._sync_serial_state_discount()
        self.assertEqual((line.price_unit, line.discount), expected)

    def test_invalid_settings(self):
        for field in ('rms_second_hand_discount', 'rms_ex_demo_discount'):
            for value in (150.0, -1.0):
                with self.subTest(field=field, value=value), self.assertRaises(ValidationError), self.env.cr.savepoint():
                    self.env['res.config.settings'].create({field: value}).execute()

    def test_disable_after_use_restores_base_for_new_lines(self):
        self._configure(True)
        used = self._line(self.lot_second_hand)
        self._assert_discount(used, 15.0)
        used.serial_ids.unlink()
        self._configure(False)
        self._assert_discount(self._line(self.lot_second_hand), 10.0)
        self._assert_discount(self._line(self.lot_ex_demo), 0.0)

    def test_zero_second_hand_discount_is_preserved(self):
        self._configure(True, second_hand=0.0)
        self._assert_discount(self._line(self.lot_second_hand), 0.0)
        settings = self.env['res.config.settings'].create({})
        self.assertAlmostEqual(settings.rms_second_hand_discount, 0.0)

    def test_parameter_parsing_on_line_save(self):
        params = self.env['ir.config_parameter'].sudo()
        prefix = 'rms_sale_unit_state.'
        params.set_param(prefix + 'second_hand_discount', '15')
        for value, expected in (('true', 15), ('True', 15), ('1', 15),
                                ('', 10), ('False', 10), ('0', 10)):
            with self.subTest(value=value):
                params.set_param(prefix + 'custom_discounts', value)
                line = self._line(self.lot_second_hand)
                self._assert_discount(line, expected)
                line.serial_ids.unlink()
        params.set_param(prefix + 'custom_discounts', 'true')
        for value, expected in (('abc', 10), ('150', 10), ('15,5', 15.5),
                                ('nan', 10), ('inf', 10), ('-1', 10)):
            with self.subTest(value=value):
                params.set_param(prefix + 'second_hand_discount', value)
                line = self._line(self.lot_second_hand)
                self._assert_discount(line, expected)
                line.serial_ids.unlink()

    def _triple_pricelist(self):
        if 'discount1' not in self.env['sale.order.line']._fields:
            self.skipTest('El descuento triple no está instalado')
        selection = self.env['product.pricelist.item']._fields['compute_price'].selection
        if callable(selection):
            selection = selection(self.env['product.pricelist.item'])
        if 'triple_discount' not in dict(selection):
            self.skipTest('La tarifa de descuento triple no está instalada')
        pricelist = self.env['product.pricelist'].create({
            'name': 'Tarifa 30/10/0', 'currency_id': self.env.company.currency_id.id,
        })
        self.env['product.pricelist.item'].create({
            'pricelist_id': pricelist.id, 'applied_on': '1_product',
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'compute_price': 'triple_discount', 'discount1': 30, 'discount2': 10,
            'discount3': 0, 'percent_price': 37, 'price_discount': 37,
        })
        self.order.pricelist_id = pricelist

    def _reload_discounts(self, line):
        fields = ['discount1', 'discount2', 'discount3', 'discount']
        line.flush_recordset(fields)
        line.invalidate_recordset(fields)

    def test_update_prices_and_quantity_preserve_serial_discount(self):
        self._triple_pricelist()
        self._configure(True, second_hand=15)
        line = self._line(self.lot_second_hand)
        self.order.action_update_prices()
        self._reload_discounts(line)
        self._assert_discount(line, 15)
        second_lot = self.env['stock.lot'].create({
            'name': 'SERIE-SEGUNDA-MANO-2', 'product_id': self.product.id,
            'product_state_id': self.lot_second_hand.product_state_id.id,
            'custom_price': 60.0, 'company_id': self.env.company.id,
        })
        line.write({
            'product_uom_qty': 2,
            'serial_ids': [(0, 0, {'lot_id': second_lot.id})],
        })
        self._reload_discounts(line)
        self._assert_discount(line, 15)

    def test_update_prices_disabled_keeps_pricelist_behavior(self):
        self._triple_pricelist()
        self._configure(False)
        line = self._line(self.lot_second_hand)
        self._assert_discount(line, 10)
        self.order.action_update_prices()
        self._reload_discounts(line)
        # Sin este módulo, actualizar precios aplica la tarifa 30/10/0 (total 37 %).
        self.assertEqual((line.discount1, line.discount2, line.discount3), (30, 10, 0))
        self.assertAlmostEqual(line.discount, 37)

    def test_settings_without_changes_preserve_parameter_strings(self):
        params = self.env['ir.config_parameter'].sudo()
        originals = {
            'rms_sale_unit_state.custom_discounts': 'True',
            'rms_sale_unit_state.second_hand_discount': '15.50',
            'rms_sale_unit_state.ex_demo_discount': '5.000',
        }
        for key, value in originals.items():
            params.set_param(key, value)
        self.env['res.config.settings'].create({}).execute()
        for key, value in originals.items():
            self.assertEqual(params.get_param(key), value)

    def test_uninstall_hook_removes_only_own_parameters(self):
        from odoo.addons.rms_sale_unit_state import uninstall_hook

        params = self.env['ir.config_parameter'].sudo()
        keys = [
            'rms_sale_unit_state.custom_discounts',
            'rms_sale_unit_state.second_hand_discount',
            'rms_sale_unit_state.ex_demo_discount',
        ]
        for key in keys:
            params.set_param(key, '1')
        unrelated = 'rms_sale_unit_state_test.unrelated'
        params.set_param(unrelated, 'keep')
        uninstall_hook(self.env)
        for key in keys:
            self.assertFalse(params.search([('key', '=', key)]))
        self.assertEqual(params.get_param(unrelated), 'keep')
