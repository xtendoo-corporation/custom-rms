import base64
import io
import re

from openpyxl import load_workbook

from odoo.exceptions import UserError
from odoo.tools.misc import file_path
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMeyerRA(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env['res.partner'].create({'name': 'Sala cliente', 'is_company': True})
        cls.contact = cls.env['res.partner'].create({'name': 'Contacto', 'parent_id': cls.customer.id})
        cls.factory = cls.env['res.partner'].create({'name': 'Meyer Sound'})

    def _shipment(self, ra='5972'):
        return self.env['rms.factory.shipment'].create({
            'factory_partner_id': self.factory.id, 'ra_number': ra,
        })

    def _repair(self, shipment, section, name, serial, warranty=False, fault='Avería'):
        product = self.env['product.product'].create({
            'name': name, 'default_code': 'REF-' + name, 'is_storable': True,
            'tracking': 'serial', 'rms_meyer_ra_section': section,
        })
        lot = self.env['stock.lot'].create({
            'name': serial, 'product_id': product.id, 'company_id': self.env.company.id,
        })
        repair = self.env['repair.order'].create({
            'partner_id': self.contact.id, 'product_id': product.id, 'lot_id': lot.id,
            'rms_site': 'madrid', 'rms_fault': fault,
            'rms_factory_shipment_id': shipment.id,
            'rms_host_product_name': 'Caja modelo', 'rms_host_serial': 'CAJA-1',
        })
        repair.under_warranty = warranty
        return repair

    def _export(self, shipment):
        action = shipment.action_export_meyer_xlsx()
        match = re.search(r'/web/content/(\d+)', action['url'])
        self.assertTrue(match, action)
        attachment = self.env['ir.attachment'].browse(int(match.group(1))).exists()
        self.assertTrue(attachment)
        self.assertEqual((attachment.res_model, attachment.res_id), (shipment._name, shipment.id))
        return load_workbook(io.BytesIO(base64.b64decode(attachment.datas))), attachment

    def test_sections_headers_and_values(self):
        shipment = self._shipment()
        hf = self._repair(shipment, 'hf', 'Agudos', 'HF-1', True, '  Fallo\nintermitente  ')
        self._repair(shipment, 'lf', 'Graves', 'LF-1')
        self._repair(shipment, 'module', 'Amplificador', 'AMP-1', True)
        self._repair(shipment, 'module', 'Fuente', 'AMP-2')
        self._repair(shipment, 'repair', 'Unidad', 'UNIT-1', fault='x' * 130)
        self.assertEqual(hf.rms_meyer_ra_section, 'hf')
        workbook, attachment = self._export(shipment)
        self.assertEqual(attachment.name, 'RA 5972 Meyer.xlsx')
        self.assertIn(attachment, shipment.message_ids.attachment_ids)
        for sheet, cell in [('HF DRIVERS', 'H2'), ('LF DRIVERS', 'G2'),
                            ('ELEC MODULES', 'G2'), ('REPAIRS', 'C3')]:
            self.assertEqual(workbook[sheet][cell].value, '5972')
        template = load_workbook(file_path('rms_repair_sat/static/templates/meyer_ra_template.xlsx'))
        for sheet in ('HF DRIVERS', 'LF DRIVERS', 'ELEC MODULES', 'REPAIRS'):
            for cell in ('A7', 'A8'):
                self.assertEqual(workbook[sheet][cell].value, template[sheet][cell].value)
        def row(sheet, number, width):
            return [workbook[sheet].cell(number, column).value for column in range(1, width + 1)]
        self.assertEqual(row('HF DRIVERS', 9, 9),
                         ['Agudos', 'REF-Agudos', 'HF-1', 'Caja modelo', 'CAJA-1', 'W', None,
                          'Fallo intermitente', 'Sala cliente'])
        self.assertEqual(row('LF DRIVERS', 9, 7),
                         ['Graves', 'REF-Graves', 'LF-1', 'Caja modelo', 'CAJA-1', 'NW', 'Avería'])
        modules = [row('ELEC MODULES', number, 8) for number in (9, 10)]
        self.assertCountEqual(modules, [
            ['Amplificador', 'REF-Amplificador', 'AMP-1', 'Caja modelo', 'CAJA-1', 'W', 'Avería', 'Sala cliente'],
            ['Fuente', 'REF-Fuente', 'AMP-2', 'Caja modelo', 'CAJA-1', 'NW', 'Avería', 'Sala cliente'],
        ])
        self.assertEqual(row('REPAIRS', 9, 3), ['Unidad', 'UNIT-1', 'x' * 120])

    def test_missing_section_lists_repair(self):
        shipment = self._shipment()
        repair = self._repair(shipment, False, 'Sin sección', 'SIN-1')
        with self.assertRaisesRegex(UserError, re.escape(repair.name)):
            shipment.action_export_meyer_xlsx()

    def test_overflow(self):
        shipment = self._shipment()
        for index in range(28):  # REPAIRS has 27 data rows, 9 through 35.
            self._repair(shipment, 'repair', 'Unidad %s' % index, 'SER-%s' % index)
        with self.assertRaises(UserError):
            shipment.action_export_meyer_xlsx()
