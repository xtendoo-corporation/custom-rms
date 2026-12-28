# -*- coding: utf-8 -*-
import base64
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSatBatchV8(TransactionCase):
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
        cls.accessory = cls.env.ref('rms_repair_sat.accessory_none')
        cls.milo = cls.env['product.product'].create({'name': 'MILO test', 'is_storable': True,
                                                      'tracking': 'serial', 'categ_id': cls.categ.id})
        cls.mica = cls.env['product.product'].create({'name': 'MICA test', 'is_storable': True,
                                                      'tracking': 'serial', 'categ_id': cls.categ.id})

    # ------------------------------------------------------------------
    # Entrada SAT agrupada (Alonso)
    # ------------------------------------------------------------------
    def _batch(self, way='courier'):
        batch = self.env['rms.repair.batch'].create({
            'partner_id': self.customer.id, 'rms_contact_id': self.contact.id, 'rms_site': 'madrid',
            'rms_entry_way': way, 'rms_tracking_ref': 'ENV-LOTE', 'rms_fault': 'Revisión general',
            'rms_accessory_ids': [Command.set(self.accessory.ids)]})
        self.env['ir.attachment'].create({'name': 'conjunto.png', 'res_model': 'rms.repair.batch', 'res_id': batch.id,
                                          'mimetype': 'image/png', 'datas': base64.b64encode(b'foto')})
        return batch

    def _add(self, batch, **vals):
        wizard = self.env['rms.repair.batch.add.wizard'].create(dict({'batch_id': batch.id}, **vals))
        return wizard.action_confirm()

    def _add_five(self, batch):
        self._add(batch, mode='one', product_id=self.milo.id, serials='MILO-1\nMILO-2\r\n MILO-3 ')
        self._add(batch, mode='lines', line_ids=[Command.create({'product_id': self.mica.id, 'serial': 'MICA-1'}),
                                                 Command.create({'product_id': self.mica.id, 'serial': 'MICA-2'})])

    def test_batch_creates_one_repair_per_serial(self):
        batch = self._batch()
        self.assertTrue(batch.name.startswith('SATG/'))
        self._add_five(batch)
        self.assertEqual(batch.repair_count, 5)
        self.assertEqual(sorted(batch.repair_ids.mapped('rms_serial_in')),
                         ['MICA-1', 'MICA-2', 'MILO-1', 'MILO-2', 'MILO-3'])
        self.assertEqual(set(batch.repair_ids.mapped('partner_id')), {self.customer})
        self.assertEqual(set(batch.repair_ids.mapped('rms_fault')), {'Revisión general'})
        self.assertEqual(batch.pending_entry_count, 5)

    def test_batch_rejects_repeated_and_open_serials(self):
        batch = self._batch()
        with self.assertRaises(UserError):
            self._add(batch, mode='one', product_id=self.milo.id, serials='DUP-1\nDUP-1')
        self.assertEqual(batch.repair_count, 0)
        self._add(batch, mode='one', product_id=self.milo.id, serials='DUP-1')
        with self.assertRaises(UserError):
            self._add(batch, mode='one', product_id=self.milo.id, serials='DUP-1')
        other = self._batch()
        with self.assertRaises(UserError):
            self._add(other, mode='one', product_id=self.milo.id, serials='DUP-1')
        self.assertEqual(other.repair_count, 0)

    def test_batch_register_entry_sends_one_receipt(self):
        batch = self._batch('courier')
        self._add_five(batch)
        with patch.object(type(self.env['ir.actions.report']), '_render_qweb_pdf', autospec=True,
                          return_value=(b'%PDF-1.4 test', 'pdf')):
            batch.action_register_entry()
        self.assertEqual(batch.in_sat_count, 5)
        self.assertEqual(batch.pending_entry_count, 0)
        self.assertTrue(all(batch.repair_ids.mapped('lot_id')))
        repair_mails = self.env['mail.mail'].sudo().search([('model', '=', 'repair.order'),
                                                            ('res_id', 'in', batch.repair_ids.ids)])
        self.assertFalse(repair_mails)
        batch_mails = self.env['mail.mail'].sudo().search([('model', '=', 'rms.repair.batch'), ('res_id', '=', batch.id)])
        self.assertEqual(len(batch_mails), 1)
        self.assertEqual(batch_mails.email_to, self.contact.email)
        self.assertEqual(len(batch_mails.attachment_ids), 1)
        with self.assertRaises(UserError):
            batch.write({'partner_id': self.sage_customer.id})

    def test_batch_receipt_report_lists_equipment(self):
        batch = self._batch('hand')
        self._add_five(batch)
        report = self.env.ref('rms_repair_sat.action_report_batch_receipt')
        html, _format = self.env['ir.actions.report']._render_qweb_html(report, batch.ids)
        html = html.decode() if isinstance(html, bytes) else html
        self.assertIn(batch.name, html)
        for serial in ('MILO-1', 'MILO-3', 'MICA-2'):
            self.assertIn(serial, html)
        self.assertIn('Firma del cliente:', html)

    def test_repair_shows_batch_and_partner_button(self):
        batch = self._batch()
        self._add(batch, mode='one', product_id=self.milo.id, serials='VIS-1')
        repairs = self.env['repair.order'].search([('rms_batch_id', '=', batch.id)])
        self.assertEqual(len(repairs), 1)
        self.assertEqual(self.customer.rms_repair_batch_count, 1)
        action = self.customer.action_rms_open_repair_batches()
        self.assertEqual(self.env['rms.repair.batch'].search(action['domain']), batch)
