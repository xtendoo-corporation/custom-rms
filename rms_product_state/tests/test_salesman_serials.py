from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestSalesmanSerials(TransactionCase):
    """Un comercial sin permiso de Inventario elige series con la ACL estándar (sin sudo)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # estos tests presupuestan 2ª Mano suelta: el bloqueo tiene su propio test (test_second_hand_pack)
        cls.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
        cls.salesman = new_test_user(
            cls.env, login='ps_salesman', groups='base.group_user,sales_team.group_sale_salesman')
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente comercial'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo comercial', 'list_price': 100.0, 'tracking': 'serial'})
        cls.lot = cls.env['stock.lot'].create({
            'name': 'COM-001', 'product_id': cls.product.id,
            'company_id': cls.env.company.id,
            'product_state_id': cls.env.ref('rms_product_state.state_second_hand').id,
            'custom_price': 60.0})
        cls.order = cls.env['sale.order'].create(
            {'partner_id': cls.partner.id, 'user_id': cls.salesman.id})
        cls.line = cls.env['sale.order.line'].create(
            {'order_id': cls.order.id, 'product_id': cls.product.id})

    def test_read_only_access(self):
        Lot = self.env['stock.lot'].with_user(self.salesman)
        self.assertEqual(Lot.search([('id', '=', self.lot.id)]).name, 'COM-001')
        with self.assertRaises(AccessError), self.cr.savepoint():
            Lot.browse(self.lot.id).write({'custom_price': 1.0})
        with self.assertRaises(AccessError), self.cr.savepoint():
            Lot.create({'name': 'X', 'product_id': self.product.id,
                        'company_id': self.env.company.id})

    def test_selector_flow(self):
        Wizard = self.env['sale.order.line.serial.selector.wizard'].with_user(self.salesman)
        wizard = Wizard.create({'sale_order_line_id': self.line.id, 'state_code': 'second_hand'})
        self.assertIn(self.lot.id, [c['id'] for c in wizard.lot_candidates])
        wizard.lot_ids = self.lot
        wizard.action_confirm()
        line = self.line.with_user(self.salesman)
        self.assertEqual(line.serial_ids.lot_id, self.lot)
        self.assertEqual(line.price_unit, 60.0)

    def test_other_company_lot_hidden(self):
        company = self.env['res.company'].create({'name': 'Otra cia'})
        lot = self.env['stock.lot'].create({
            'name': 'COM-OTRA', 'product_id': self.product.id, 'company_id': company.id})
        found = self.env['stock.lot'].with_user(self.salesman).search([('id', '=', lot.id)])
        self.assertFalse(found)

    def test_line_for_selector(self):
        order = self.order.with_user(self.salesman)
        self.assertEqual(order.rms_line_for_selector(0, self.product.id), self.line.id)
        self.assertFalse(order.rms_line_for_selector(5, self.product.id))
        self.assertFalse(order.rms_line_for_selector(0, self.product.id + 999))
        self.assertFalse(order.rms_line_for_selector('0', self.product.id))
