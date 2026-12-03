import base64
import io
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestFactoryShipment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.warehouse.code = 'RMS1'
        cls.env['stock.warehouse']._rms_setup_sat()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente palé'})
        cls.contact = cls.env['res.partner'].create({'name': 'Contacto', 'parent_id': cls.customer.id})
        cls.factory = cls.env['res.partner'].create({'name': 'Fábrica palé'})
        cls.product = cls.env['product.product'].create({'name': 'Equipo palé', 'is_storable': True, 'tracking': 'serial', 'default_code': 'PART-1'})
        cls.accessory = cls.env.ref('rms_repair_sat.accessory_none')

    def _entry(self, serial):
        repair = self.env['repair.order'].create({'partner_id': self.customer.id, 'rms_contact_id': self.contact.id,
            'product_id': self.product.id, 'rms_site': 'madrid', 'rms_serial_in': serial, 'rms_fault': 'Avería',
            'rms_accessory_ids': [Command.set(self.accessory.ids)]})
        self.env['ir.attachment'].create({'name': 'foto.png', 'res_model': 'repair.order', 'res_id': repair.id,
            'mimetype': 'image/png', 'datas': base64.b64encode(b'foto')})
        repair.action_rms_register_entry()
        return repair

    def _shipment(self):
        return self.env['rms.factory.shipment'].create({'factory_partner_id': self.factory.id, 'tracking_ref': 'TRACK', 'shipping_cost': 20})

    def test_send_export_and_close_after_all_returns(self):
        repairs = self._entry('PALE-1') | self._entry('PALE-2')
        shipment = self._shipment()
        self.env['rms.factory.shipment.add.wizard'].create({'shipment_id': shipment.id, 'repair_ids': [Command.set(repairs.ids)]}).action_confirm()
        repairs[0].rms_rma_number = 'RMA-1'
        repairs[1].rms_rma_number = 'RMA-2'
        self.assertTrue(shipment.name.startswith('EF/'))
        shipment.action_send()
        self.assertEqual(shipment.state, 'sent')
        self.assertEqual(repairs.mapped('rms_factory_shipping_cost'), [10, 10])
        self.assertEqual(set(repairs.mapped('rms_factory_tracking_ref')), {'TRACK'})
        self.assertEqual(set(repairs.mapped('rms_stage')), {'factory'})
        self.assertEqual(shipment._rms_export_rows()[0][2], 'PART-1')
        shipment.action_export_xlsx()
        self.assertTrue(base64.b64decode(shipment.export_file).startswith(b'PK'))
        self.env['rms.repair.factory.return.wizard'].create({'repair_id': repairs[0].id}).action_confirm()
        self.assertEqual(shipment.state, 'sent')
        self.env['rms.repair.factory.return.wizard'].create({'repair_id': repairs[1].id}).action_confirm()
        self.assertEqual(shipment.state, 'closed')

    def test_missing_rma_and_invalid_candidates(self):
        repair = self._entry('PALE-ERR')
        shipment = self._shipment()
        self.env['rms.factory.shipment.add.wizard'].create({'shipment_id': shipment.id, 'repair_ids': [Command.set(repair.ids)]}).action_confirm()
        with self.assertRaisesRegex(UserError, repair.name):
            shipment.action_send()
        self.assertEqual(repair.rms_stage, 'received')
        other = self._shipment()
        with self.assertRaises(UserError):
            self.env['rms.factory.shipment.add.wizard'].create({'shipment_id': other.id, 'repair_ids': [Command.set(repair.ids)]}).action_confirm()
        repair.rms_rma_number = 'RMA'
        shipment.action_send()
        with self.assertRaises(UserError):
            shipment.action_send()

    def test_global_ra_fills_only_missing_rma(self):
        repairs = self._entry('GLOBAL-1') | self._entry('GLOBAL-2')
        shipment = self._shipment()
        shipment.ra_number = '5972'
        self.env['rms.factory.shipment.add.wizard'].create({
            'shipment_id': shipment.id, 'repair_ids': [Command.set(repairs.ids)]
        }).action_confirm()
        repairs[1].rms_rma_number = 'PROPIO'
        shipment.action_send()
        self.assertEqual(repairs[0].rms_rma_number, '5972')
        self.assertEqual(repairs[1].rms_rma_number, 'PROPIO')
