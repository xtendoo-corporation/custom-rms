# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSatSageWarrantyV8(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.warehouse.code = 'RMS1'
        cls.env['stock.warehouse']._rms_setup_sat()
        cls.stock = cls.warehouse.lot_stock_id
        cls.categ = cls.env['product.category'].create({'name': 'SAT v8', 'rms_warranty_months': 24})
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente lote', 'email': 'lote@example.test'})
        cls.contact = cls.env['res.partner'].create({'name': 'Contacto lote', 'parent_id': cls.customer.id,
                                                     'email': 'contacto.lote@example.test'})
        cls.sage_customer = cls.env['res.partner'].create({'name': 'Cliente Sage'})
        cls.milo = cls.env['product.product'].create({'name': 'MILO test', 'is_storable': True,
                                                      'tracking': 'serial', 'categ_id': cls.categ.id})

    # ------------------------------------------------------------------
    # Garantía: venta en Odoo frente a venta en Sage
    # ------------------------------------------------------------------
    def _lot(self, name, sage_date=False):
        return self.env['stock.lot'].create({'product_id': self.milo.id, 'name': name, 'company_id': self.company.id,
                                             'rms_sage_sale_date': sage_date,
                                             'rms_sage_partner_id': self.sage_customer.id if sage_date else False,
                                             'rms_sage_invoice_ref': 'A 1234' if sage_date else False})

    def _deliver(self, lot, date):
        self.env['stock.quant']._update_available_quantity(self.milo, self.stock, 1, lot_id=lot)
        customers = self.env.ref('stock.stock_location_customers')
        move = self.env['stock.move'].create({
            'product_id': self.milo.id, 'product_uom': self.milo.uom_id.id, 'product_uom_qty': 1,
            'location_id': self.stock.id, 'location_dest_id': customers.id, 'company_id': self.company.id,
            'partner_id': self.customer.id,
            'move_line_ids': [Command.create({'product_id': self.milo.id, 'product_uom_id': self.milo.uom_id.id,
                                              'quantity': 1, 'lot_id': lot.id, 'location_id': self.stock.id,
                                              'location_dest_id': customers.id, 'company_id': self.company.id})]})
        move._action_confirm()
        move.picked = True
        move._action_done()
        move.move_line_ids.date = fields.Datetime.to_datetime(date)

    def _single_repair(self, lot):
        repair = self.env['repair.order'].create({
            'partner_id': self.customer.id, 'product_id': self.milo.id, 'lot_id': lot.id, 'rms_site': 'madrid'})
        repair._onchange_rms_lot_warranty()
        return repair

    def test_warranty_only_sage(self):
        sold = fields.Date.today() - relativedelta(months=10)
        repair = self._single_repair(self._lot('SAGE-ONLY', sold))
        self.assertEqual(repair.rms_sale_date, sold)
        self.assertEqual(repair.rms_sale_origin, 'sage')
        self.assertEqual(repair.rms_sale_partner_name, 'Cliente Sage')
        self.assertEqual(repair.rms_warranty_end, sold + relativedelta(months=24))
        self.assertTrue(repair.under_warranty)

    def test_warranty_only_odoo(self):
        sold = fields.Date.today() - relativedelta(months=30)
        lot = self._lot('ODOO-ONLY')
        self._deliver(lot, sold)
        repair = self._single_repair(lot)
        self.assertEqual(repair.rms_sale_date, sold)
        self.assertEqual(repair.rms_sale_origin, 'odoo')
        self.assertFalse(repair.under_warranty)

    def test_warranty_most_recent_wins(self):
        old, recent = fields.Date.today() - relativedelta(months=40), fields.Date.today() - relativedelta(months=3)
        lot = self._lot('BOTH-SAGE-NEWER', recent)
        self._deliver(lot, old)
        repair = self._single_repair(lot)
        self.assertEqual((repair.rms_sale_date, repair.rms_sale_origin), (recent, 'sage'))
        lot2 = self._lot('BOTH-ODOO-NEWER', old)
        self._deliver(lot2, recent)
        repair2 = self._single_repair(lot2)
        self.assertEqual((repair2.rms_sale_date, repair2.rms_sale_origin), (recent, 'odoo'))
        self.assertEqual(repair2.rms_sale_partner_name, 'Cliente lote')

    def test_warranty_none_and_recompute_on_load(self):
        lot = self._lot('NO-SALE')
        repair = self._single_repair(lot)
        self.assertFalse(repair.rms_sale_date)
        self.assertFalse(repair.rms_sale_origin)
        # Al cargar después la venta de Sage, la reparación se recalcula sola.
        sold = fields.Date.today() - relativedelta(months=5)
        lot.write({'rms_sage_sale_date': sold, 'rms_sage_partner_name': 'CLIENTE SOLO TEXTO'})
        self.assertEqual(repair.rms_sale_date, sold)
        self.assertEqual(repair.rms_sale_partner_name, 'CLIENTE SOLO TEXTO')

    def test_sage_fields_only_sat_manager(self):
        lot = self._lot('PERMISOS')
        warehouse_user = new_test_user(self.env, login='sat_almacen_v8',
                                       groups='rms_repair_sat.group_sat_warehouse')
        with self.assertRaises(AccessError):
            lot.with_user(warehouse_user).write({'rms_sage_sale_date': fields.Date.today()})
        lot.with_user(warehouse_user).write({'ref': 'otra cosa'})
        manager = new_test_user(self.env, login='sat_resp_v8', groups='rms_repair_sat.group_sat_manager')
        lot.with_user(manager).write({'rms_sage_invoice_ref': 'A 99'})
        self.assertEqual(lot.rms_sage_invoice_ref, 'A 99')
