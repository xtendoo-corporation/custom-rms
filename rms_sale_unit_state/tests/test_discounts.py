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
