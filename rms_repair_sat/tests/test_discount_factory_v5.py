import base64

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestDiscountFactoryV5(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.warehouse.code = 'RMS1'
        cls.env['stock.warehouse']._rms_setup_sat()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente QA descuentos'})
        cls.contact = cls.env['res.partner'].create({'name': 'Contacto QA descuentos', 'parent_id': cls.customer.id})
        cls.vendor = cls.env['res.partner'].create({'name': 'Fábrica QA descuentos'})
        cls.accessory = cls.env.ref('rms_repair_sat.accessory_none')
        cls.equipment = cls.env['product.product'].create({
            'name': 'Equipo QA descuentos', 'is_storable': True, 'tracking': 'serial'})
        cls.part = cls.env['product.product'].create({
            'name': 'Pieza QA descuentos', 'is_storable': True, 'tracking': 'serial',
            'list_price': 1000, 'taxes_id': [Command.clear()]})
        cls.used_state = cls.env['product.state'].search([('code', '=', 'second_hand')], limit=1)
        params = cls.env['ir.config_parameter'].sudo()
        params.set_param('rms_repair_sat.parts_discount', '30')
        params.set_param('rms_repair_sat.used_extra_discount', '50')

    def _part_lot(self, name, custom_price=0):
        lot = self.env['stock.lot'].create({
            'name': name, 'product_id': self.part.id, 'company_id': self.company.id,
            'product_state_id': self.used_state.id, 'custom_price': custom_price})
        self.env['stock.quant']._update_available_quantity(
            self.part, self.warehouse.lot_stock_id, 1, lot_id=lot)
        return lot

    def _quote(self):
        repair = self.env['repair.order'].create({
            'partner_id': self.customer.id, 'product_id': self.equipment.id, 'rms_site': 'madrid',
            'move_ids': [Command.create({'product_id': self.part.id, 'product_uom_qty': 1,
                                         'repair_line_type': 'add'})]})
        repair.action_create_sale_order()
        return repair

    def test_used_part_discounts_survive_serial_add_write_remove(self):
        lot = self._part_lot('PART-QA-USED')
        repair = self._quote()
        repair.action_rms_add_used_alternative()
        repair.action_rms_choose_used()
        line = repair.sale_order_id.order_line.filtered('rms_used_alternative_of_id')
        self.assertEqual((line.discount1, line.discount2, line.discount3), (30, 50, 0))
        line.serial_ids.write({'lot_id': lot.id})
        self.assertEqual((line.discount1, line.discount2, line.discount3), (30, 50, 0))
        self.assertAlmostEqual(line.price_subtotal, 350)
        line.serial_ids.unlink()
        self.assertEqual((line.discount1, line.discount2, line.discount3), (30, 50, 0))
        self.assertAlmostEqual(line.price_subtotal, 350)
        self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id,
                                                    'lot_id': lot.id, 'price_unit': 1000})
        self.assertEqual((line.discount1, line.discount2, line.discount3), (30, 50, 0))
        self.assertAlmostEqual(line.price_subtotal, 350)

    def test_new_part_discount_survives_serial_sync(self):
        lot = self._part_lot('PART-QA-NEW')
        repair = self._quote()
        line = repair.sale_order_id.order_line.filtered(lambda item: item.product_id == self.part)
        self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id,
                                                    'lot_id': lot.id, 'price_unit': 1000})
        self.assertEqual((line.discount1, line.discount2, line.discount3), (30, 0, 0))
        line.serial_ids.unlink()
        self.assertEqual((line.discount1, line.discount2, line.discount3), (30, 0, 0))
        self.assertAlmostEqual(line.price_subtotal, 700)

    def test_used_custom_price_survives_serial_sync(self):
        self._part_lot('PART-QA-CUSTOM', custom_price=420)
        repair = self._quote()
        repair.action_rms_add_used_alternative()
        repair.action_rms_choose_used()
        line = repair.sale_order_id.order_line.filtered('rms_used_alternative_of_id')
        line.serial_ids.unlink()
        self.assertEqual((line.price_unit, line.discount1, line.discount2, line.discount3), (420, 0, 0, 0))
        self.assertAlmostEqual(line.price_subtotal, 420)

    def test_factory_replacement_rejects_existing_stock_serial(self):
        existing = self.env['stock.lot'].create({'name': 'EXISTENTE-QA', 'product_id': self.equipment.id,
                                                  'company_id': self.company.id})
        self.env['stock.quant']._update_available_quantity(
            self.equipment, self.warehouse.lot_stock_id, 1, lot_id=existing)
        repair = self.env['repair.order'].create({
            'partner_id': self.customer.id, 'rms_contact_id': self.contact.id,
            'product_id': self.equipment.id, 'rms_site': 'madrid', 'rms_serial_in': 'FAB-QA-ORIGEN',
            'rms_fault': 'No funciona', 'rms_accessory_ids': [Command.set(self.accessory.ids)]})
        self.env['ir.attachment'].create({'name': 'foto.png', 'res_model': 'repair.order',
            'res_id': repair.id, 'mimetype': 'image/png', 'datas': base64.b64encode(b'foto')})
        repair.action_rms_register_entry()
        self.env['rms.repair.factory.wizard'].create({
            'repair_id': repair.id, 'partner_id': self.vendor.id, 'rma_number': 'RMA-QA'}).action_confirm()
        old_lot = repair.lot_id
        wizard = self.env['rms.repair.factory.return.wizard'].create({
            'repair_id': repair.id, 'result': 'replaced', 'new_serial': existing.name})
        expected = 'El nº de serie %s ya está en stock en %s: usa otro.' % (
            existing.name, self.warehouse.lot_stock_id.complete_name)
        with self.assertRaises(UserError) as error:
            wizard.action_confirm()
        self.assertEqual(str(error.exception), expected)
        self.assertEqual(repair.lot_id, old_lot)
        self.assertEqual(repair.rms_stage, 'factory')
        quant = self.env['stock.quant'].search([('lot_id', '=', existing.id),
                                                ('location_id.usage', '=', 'internal'), ('quantity', '>', 0)])
        self.assertEqual(sum(quant.mapped('quantity')), 1)
