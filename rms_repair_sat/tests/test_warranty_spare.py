from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestWarrantySpare(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.warehouse.code = 'RMS1'
        cls.env['stock.warehouse']._rms_setup_sat()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente repuestos', 'user_id': cls.env.user.id})
        cls.product = cls.env['product.product'].create({'name': 'Repuesto', 'is_storable': True,
                                                        'tracking': 'serial', 'list_price': 100})
        cls.lot = cls.env['stock.lot'].create({'name': 'NUEVO-RG', 'product_id': cls.product.id,
                                               'company_id': cls.env.company.id})
        cls.env['stock.quant']._update_available_quantity(cls.product, cls.warehouse.lot_stock_id, 1, lot_id=cls.lot)

    def _spare(self):
        return self.env['rms.warranty.spare'].create({'partner_id': self.customer.id, 'site': 'madrid',
            'spare_product_id': self.product.id, 'spare_lot_id': self.lot.id, 'fault': 'No funciona'})

    def _receive(self, rec):
        rec.action_send()
        rec.returned_lot_name = 'AVERIA-RG'
        rec.action_receive()

    def _review(self, rec, result='confirmed', outcome='warranty'):
        self.env['rms.warranty.spare.check.wizard'].create({'spare_id': rec.id, 'check_result': result,
            'outcome': outcome, 'check_note': 'Comprobado'}).action_confirm()

    def test_warranty_flow_and_ra(self):
        self.product.rms_meyer_ra_section = 'module'
        equipment = self.env['product.product'].create({'name': 'Altavoz del cliente'})
        rec = self._spare()
        rec.write({'equipment_product_id': equipment.id, 'equipment_lot_name': 'ALT-1'})
        self.assertEqual(rec.user_id, self.env.user)
        self._receive(rec)
        self.assertEqual(rec.delivery_picking_id.state, 'done')
        self.assertEqual(rec.return_picking_id.state, 'done')
        self.assertEqual(rec.return_due_date, fields.Date.context_today(rec) + timedelta(days=30))
        self.assertEqual(rec.return_picking_id.move_line_ids.owner_id.id, False)
        self.assertEqual(rec.return_picking_id.location_dest_id, self.warehouse.rms_ra_location_id)
        self._review(rec)
        rec.action_close()
        self.assertEqual(rec.state, 'done')
        self.assertEqual(rec.ra_repair_id.rms_host_product_name, 'Altavoz del cliente')
        self.assertEqual(rec.ra_repair_id.rms_host_serial, 'ALT-1')
        self.assertEqual(rec.ra_repair_id.rms_meyer_ra_section, 'module')
        self.assertEqual(rec.ra_repair_id.rms_owner_type, 'company')
        self.assertEqual(rec.ra_repair_id.lot_id, rec.returned_lot_id)
        self.assertTrue(rec.ra_repair_id.rms_in_sat)
        self.assertEqual(rec.ra_repair_id.product_location_src_id, self.warehouse.rms_ra_location_id)

    def test_charged_invoice_and_overdue_once(self):
        self.env['ir.config_parameter'].sudo().set_param('rms_repair_sat.admin_user_ids', '[%s]' % self.env.user.id)
        rec = self._spare()
        rec.action_send()
        rec.return_due_date = fields.Date.context_today(rec) - timedelta(days=1)
        rec._cron_overdue()
        rec._cron_overdue()
        activities = self.env['mail.activity'].search([('res_model', '=', rec._name), ('res_id', '=', rec.id)])
        self.assertEqual(len(activities.filtered(lambda a: 'no ha devuelto' in a.summary)), 1)
        rec.returned_lot_name = 'AVERIA-FACTURA'
        rec.action_receive()
        self._review(rec, 'misuse', 'charged')
        rec.action_close()
        self.assertEqual(rec.invoice_id.state, 'draft')
        self.assertEqual(rec.invoice_id.move_type, 'out_invoice')
        self.assertAlmostEqual(rec.invoice_id.invoice_line_ids[0].price_subtotal, 70)
        self.assertTrue(self.env['mail.activity'].search([('res_model', '=', rec._name), ('res_id', '=', rec.id),
            ('summary', '=', 'Facturar repuesto %s' % rec.name), ('user_id', '=', self.env.user.id)]))

    def test_invalid_steps_and_missing_return_serial(self):
        rec = self._spare()
        with self.assertRaises(UserError):
            rec.action_receive()
        with self.assertRaises(UserError):
            rec.action_close()
        rec.action_send()
        with self.assertRaises(UserError):
            rec.action_send()
        with self.assertRaises(UserError):
            rec.action_receive()
        with self.assertRaises(UserError):
            rec.action_review()

    def test_existing_lot_at_customer_reused(self):
        existing = self.env['stock.lot'].create({'name': 'DEVUELTA', 'product_id': self.product.id,
                                                 'company_id': self.env.company.id})
        self.env['stock.quant']._update_available_quantity(self.product, self.customer.property_stock_customer, 1, lot_id=existing)
        rec = self._spare()
        rec.action_send()
        rec.returned_lot_name = existing.name
        rec.action_receive()
        self.assertEqual(rec.returned_lot_id, existing)

    def test_untracked_product_rejected(self):
        product = self.env['product.product'].create({'name': 'Sin seguimiento', 'is_storable': True})
        lot = self.env['stock.lot'].create({'name': 'ERROR', 'product_id': product.id, 'company_id': self.env.company.id})
        with self.assertRaises(ValidationError):
            self.env['rms.warranty.spare'].create({'partner_id': self.customer.id, 'site': 'madrid',
                'spare_product_id': product.id, 'spare_lot_id': lot.id})

    def test_existing_lot_at_supplier_and_negative_customer(self):
        lot = self.env['stock.lot'].create({'name': 'PROVEEDOR', 'product_id': self.product.id,
                                             'company_id': self.env.company.id})
        supplier = self.env.ref('stock.stock_location_suppliers')
        customer = self.customer.property_stock_customer
        self.env['stock.quant']._update_available_quantity(self.product, supplier, 1, lot_id=lot)
        self.env['stock.quant']._update_available_quantity(self.product, customer, -1, lot_id=lot)
        rec = self._spare()
        rec.action_send()
        rec.returned_lot_name = lot.name
        rec.action_receive()
        self.assertEqual(rec.returned_lot_id, lot)
        self.assertEqual(rec.return_picking_id.location_id, supplier)

    def test_technician_can_close_charged_spare(self):
        technician = self.env['res.users'].create({'name': 'Técnico repuestos',
            'login': 'tecnico_repuestos_test', 'group_ids': [(6, 0, [
                self.env.ref('base.group_user').id, self.env.ref('rms_repair_sat.group_sat_technician').id])]})
        rec = self._spare()
        self._receive(rec)
        self._review(rec, 'misuse', 'charged')
        rec.with_user(technician).action_close()
        self.assertEqual(rec.invoice_id.state, 'draft')

    def test_unavailable_lot_and_wrong_product(self):
        lot = self.env['stock.lot'].create({'name': 'SIN-STOCK', 'product_id': self.product.id,
                                             'company_id': self.env.company.id})
        rec = self.env['rms.warranty.spare'].create({'partner_id': self.customer.id, 'site': 'madrid',
            'spare_product_id': self.product.id, 'spare_lot_id': lot.id})
        with self.assertRaises(UserError):
            rec.action_send()
        other = self.env['product.product'].create({'name': 'Otro', 'is_storable': True, 'tracking': 'serial'})
        with self.assertRaises(ValidationError):
            self.env['rms.warranty.spare'].create({'partner_id': self.customer.id, 'site': 'madrid',
                'spare_product_id': other.id, 'spare_lot_id': lot.id})
