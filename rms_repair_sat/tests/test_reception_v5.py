import base64
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestReceptionV5(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.warehouse.code = 'RMS1'
        cls.env['stock.warehouse']._rms_setup_sat()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente QA v5'})
        cls.other = cls.env['res.partner'].create({'name': 'Otro QA v5'})
        cls.contact = cls.env['res.partner'].create({'name': 'Contacto v5', 'parent_id': cls.customer.id})
        cls.accessory = cls.env.ref('rms_repair_sat.accessory_none')
        cls.serial_product = cls.env['product.product'].create({'name': 'Equipo con serie v5', 'is_storable': True,
                                                                   'tracking': 'serial'})
        cls.plain_product = cls.env['product.product'].create({'name': 'Equipo sin serie v5', 'is_storable': True,
                                                                  'tracking': 'none'})

    def _repair(self, **values):
        vals = {'partner_id': self.customer.id, 'rms_contact_id': self.contact.id, 'rms_site': 'madrid',
                'product_id': self.serial_product.id, 'rms_serial_in': 'SERIE-QA-5',
                'rms_fault': 'No enciende', 'rms_accessory_ids': [Command.set(self.accessory.ids)]}
        vals.update(values)
        repair = self.env['repair.order'].create(vals)
        self.env['ir.attachment'].create({'name': 'foto.png', 'mimetype': 'image/png', 'datas': base64.b64encode(b'foto'),
                                           'res_model': 'repair.order', 'res_id': repair.id})
        return repair

    def test_untracked_entry_and_reports_without_serial(self):
        repair = self._repair(product_id=self.plain_product.id, rms_serial_in=False)
        repair.action_rms_register_entry()
        self.assertTrue(repair.rms_in_sat)
        self.assertFalse(repair.lot_id)
        self.assertFalse(repair.rms_entry_move_id.move_line_ids.lot_id)
        for xmlid in ('rms_repair_sat.action_report_receipt', 'rms_repair_sat.action_report_label_equipment',
                      'rms_repair_sat.action_report_label_bag'):
            report = self.env.ref(xmlid)
            html, _ = self.env['ir.actions.report']._render_qweb_html(report, [repair.id])
            self.assertTrue(html)

    def test_serial_already_in_sat_names_repair(self):
        first = self._repair()
        first.action_rms_register_entry()
        second = self._repair()
        with self.assertRaisesRegex(UserError, 'El nº de serie SERIE-QA-5 ya está en el SAT en la reparación') as exc:
            second.action_rms_register_entry()
        self.assertIn(first.name, str(exc.exception))
        self.assertFalse(second.rms_entry_move_id)

    def test_serial_quant_without_open_repair_is_also_blocked(self):
        lot = self.env['stock.lot'].create({'name': 'HISTORICO-5', 'product_id': self.serial_product.id,
                                            'company_id': self.env.company.id})
        self.env['stock.quant']._update_available_quantity(self.serial_product, self.warehouse.rms_ra_location_id, 1, lot_id=lot)
        repair = self._repair(lot_id=lot.id)
        with self.assertRaisesRegex(UserError, 'HISTORICO-5 ya está en el SAT'):
            repair.action_rms_register_entry()

    def test_cancel_inside_for_both_owners_and_empty_cancel(self):
        for owner, serial in [('customer', 'CANCEL-CLI'), ('company', 'CANCEL-PROPIO')]:
            repair = self._repair(rms_owner_type=owner, rms_serial_in=serial)
            repair.action_rms_register_entry()
            with self.assertRaisesRegex(UserError, 'sigue en el SAT'):
                repair.action_repair_cancel()
            self.assertNotEqual(repair.state, 'cancel')
        empty = self._repair(rms_serial_in='CANCEL-VACIO')
        empty.action_repair_cancel()
        self.assertEqual(empty.state, 'cancel')

    def test_partner_and_owner_locked_after_entry_but_swap_allowed(self):
        repair = self._repair()
        repair.action_rms_register_entry()
        repair.write({'partner_id': self.customer.id, 'rms_owner_type': 'customer'})
        for values in ({'partner_id': self.other.id}, {'rms_owner_type': 'company'}):
            with self.assertRaisesRegex(UserError, 'No se puede cambiar el cliente ni el propietario'):
                repair.write(values)
        replacement = self.env['stock.lot'].create({'name': 'CAMBIO-5', 'product_id': self.serial_product.id,
                                                     'company_id': self.env.company.id})
        self.env['stock.quant']._update_available_quantity(self.serial_product, self.warehouse.lot_stock_id, 1,
                                                            lot_id=replacement)
        repair.under_warranty = True
        self.env['rms.repair.swap.wizard'].create({'repair_id': repair.id, 'product_id': self.serial_product.id,
                                                   'lot_id': replacement.id}).action_confirm()
        self.assertEqual(repair.rms_owner_type, 'company')
        self.assertTrue(repair.rms_swap_done)

    def test_photo_count_batch_and_attachment_filter(self):
        first = self._repair(rms_serial_in='FOTO-1')
        second = self._repair(rms_serial_in='FOTO-2')
        self.env['ir.attachment'].create([{'name': 'otra.jpg', 'mimetype': 'image/jpeg', 'datas': base64.b64encode(b'x'),
                                          'res_model': 'repair.order', 'res_id': first.id},
                                         {'name': 'texto.txt', 'mimetype': 'text/plain', 'datas': base64.b64encode(b'x'),
                                          'res_model': 'repair.order', 'res_id': second.id}])
        (first | second).invalidate_recordset(['rms_photo_count'])
        (first | second)._compute_rms_photo_count()
        self.assertEqual((first.rms_photo_count, second.rms_photo_count), (2, 1))

    def test_warranty_batch_preserves_latest_lot_sale(self):
        first = self._repair(rms_serial_in='GAR-1')
        second = self._repair(rms_serial_in='GAR-2')
        lot1 = self.env['stock.lot'].create({'name': 'GAR-1', 'product_id': self.serial_product.id, 'company_id': self.env.company.id})
        lot2 = self.env['stock.lot'].create({'name': 'GAR-2', 'product_id': self.serial_product.id, 'company_id': self.env.company.id})
        first.lot_id, second.lot_id = lot1, lot2
        customer = self.env.ref('stock.stock_location_customers')
        for lot in (lot1, lot2):
            self.env['stock.quant']._update_available_quantity(self.serial_product, self.warehouse.lot_stock_id, 1, lot_id=lot)
        for lot, age in ((lot1, 50), (lot1, 10), (lot2, 20)):
            move = self.env['stock.move'].create({'product_id': self.serial_product.id,
                'product_uom': self.serial_product.uom_id.id, 'product_uom_qty': 1,
                'location_id': self.warehouse.lot_stock_id.id, 'location_dest_id': customer.id,
                'company_id': self.env.company.id, 'move_line_ids': [Command.create({
                    'product_id': self.serial_product.id, 'product_uom_id': self.serial_product.uom_id.id,
                    'quantity': 1, 'lot_id': lot.id, 'location_id': self.warehouse.lot_stock_id.id,
                    'location_dest_id': customer.id, 'company_id': self.env.company.id})]})
            move._action_confirm()
            move.picked = True
            move._action_done()
            move.move_line_ids.date = fields.Datetime.now() - timedelta(days=age)
            if lot == lot1 and age == 50:
                returned = self.env['stock.move'].create({'product_id': self.serial_product.id,
                    'product_uom': self.serial_product.uom_id.id, 'product_uom_qty': 1,
                    'location_id': customer.id, 'location_dest_id': self.warehouse.lot_stock_id.id,
                    'company_id': self.env.company.id, 'move_line_ids': [Command.create({
                        'product_id': self.serial_product.id, 'product_uom_id': self.serial_product.uom_id.id,
                        'quantity': 1, 'lot_id': lot.id, 'location_id': customer.id,
                        'location_dest_id': self.warehouse.lot_stock_id.id, 'company_id': self.env.company.id})]})
                returned._action_confirm()
                returned.picked = True
                returned._action_done()
        (first | second)._compute_rms_warranty()
        self.assertEqual(first.rms_sale_date, fields.Date.today() - timedelta(days=10))
        self.assertEqual(second.rms_sale_date, fields.Date.today() - timedelta(days=20))

    def test_reentry_serial_from_supplier_location(self):
        lot = self.env['stock.lot'].create({'name': 'SERIE-EXTERNA', 'product_id': self.serial_product.id,
                                            'company_id': self.env.company.id})
        supplier = self.env.ref('stock.stock_location_suppliers')
        customer = self.env.ref('stock.stock_location_customers')
        self.env['stock.quant']._update_available_quantity(self.serial_product, supplier, 1, lot_id=lot)
        self.env['stock.quant']._update_available_quantity(self.serial_product, customer, -1, lot_id=lot)
        repair = self._repair(lot_id=lot.id)
        repair.action_rms_register_entry()
        self.assertEqual(repair.rms_entry_move_id.location_id, supplier)
        self.assertTrue(repair.rms_in_sat)
