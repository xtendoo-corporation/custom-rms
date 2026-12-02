from lxml import html as html_parser

from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSatReportsV6(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env['res.partner'].create({
            'name': 'Cliente con un nombre muy largo para comprobar el ajuste de la etiqueta SAT',
            'lang': 'en_US',
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo con un nombre muy largo para comprobar el ajuste correcto en dos líneas',
            'is_storable': True,
        })
        cls.part = cls.env['product.product'].create({'name': 'Pieza interna', 'is_storable': True})
        cls.repair = cls.env['repair.order'].create({
            'partner_id': cls.customer.id, 'product_id': cls.product.id,
            'rms_fault': 'No enciende', 'rms_entry_way': 'hand',
            'internal_notes': '<p>Nota interna de reparación</p>',
            'move_ids': [Command.create({'product_id': cls.part.id, 'product_uom_qty': 1,
                                         'repair_line_type': 'add'})],
        })

    def _html(self, xmlid):
        action = self.env.ref(xmlid)
        content, kind = self.env['ir.actions.report']._render_qweb_html(action, [self.repair.id])
        self.assertEqual(kind, 'html')
        return html_parser.fromstring(content)

    def test_receipt_hides_operations_and_status_but_normal_report_keeps_them(self):
        receipt = self._html('rms_repair_sat.action_report_receipt')
        normal = self._html('repair.action_report_repair_order')
        parts = "//table[contains(concat(' ', normalize-space(@class), ' '), ' o_main_table ')]"
        self.assertFalse(receipt.xpath(parts))
        self.assertTrue(normal.xpath(parts))
        self.assertNotIn('Status:', receipt.text_content())
        self.assertIn('Status:', normal.text_content())
        self.assertNotIn('Nota interna de reparación', receipt.text_content())
        self.assertIn('Nota interna de reparación', normal.text_content())
        self.assertIn('Condiciones del servicio técnico', receipt.text_content())
        self.assertIn('Diagnóstico gratuito.', receipt.text_content())
        self.assertIn('Firma del cliente:', receipt.text_content())

    def test_equipment_and_bag_labels_fit_and_keep_barcode(self):
        """Pegatina 50x29: una línea por dato recortada con «…» si no cabe y código de barras dentro."""
        for xmlid, bag in (('rms_repair_sat.action_report_label_equipment', False),
                           ('rms_repair_sat.action_report_label_bag', True)):
            with self.subTest(bag=bag):
                document = self._html(xmlid)
                text = document.text_content()
                self.assertEqual('BOLSA ACCESORIOS' in text, bag)
                self.assertIn(self.repair.name, text)
                for name in [self.customer.name] + ([] if bag else [self.product.display_name]):
                    shown = name if len(name) <= 40 else name[:39] + '…'
                    self.assertIn(shown, text)
                containers = document.xpath("//div[contains(@style, 'width:47mm') and contains(@style, 'height:25.5mm')]")
                self.assertEqual(len(containers), 1)
                self.assertFalse(containers[0].xpath(".//*[contains(@style, 'position:absolute')]"))
                self.assertTrue(containers[0].xpath(".//img"), 'falta el código de barras')
