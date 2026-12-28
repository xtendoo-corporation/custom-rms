# -*- coding: utf-8 -*-
"""Escáner del recuento, mejoras de diciembre: crear producto sin cargar el
histórico entero, elegir el número bueno al confirmar «¿Es este?», nº de serie
en mayúsculas y producto elegido a mano que vale para una sola lectura."""

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models.sage_expected import normalize_serial

LABEL = 'SNDQ703190152400014'
SAGE = 'SNDQ7031901524040014'        # un 4 de más en Sage
READ = 'DQ703190152400014'           # lo que queda tras la regla de AtlasIED


@tagged('post_install', '-at_install')
class TestEscanerMejorasDic(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.c1 = cls.env.company
        cls.wh = cls.env['stock.warehouse'].create({'name': 'MEJDIC RMS7', 'code': 'RMS7'})
        Category = cls.env['product.category']
        cls.brand = Category.create({'name': 'MEJDIC Atlas'})
        Product = cls.env['product.product']

        def product(name, ref):
            return Product.create({'name': name, 'default_code': ref, 'categ_id': cls.brand.id,
                                   'is_storable': True, 'tracking': 'serial'})

        cls.fc = product('MEJDIC FC-8ST', 'MD-FC8ST')
        cls.other = product('MEJDIC OTRO', 'MD-OTRO')
        cls.snapshot = cls.env['rms.sage.snapshot'].create({
            'name': 'Mejdic 01', 'brand_categ_id': cls.brand.id, 'sage_company_code': '01', 'company_id': cls.c1.id})
        cls.l_real = cls._line(cls.fc, SAGE)
        cls.l_upper = cls._line(cls.fc, 'EAYZ01034')
        cls.env['rms.sage.warehouse']._setup_default_links()
        cls.Operator = cls.env['rms.stock.count.operator']
        cls.Scan = cls.env['rms.stock.count.scan']
        cls.session = cls.env['rms.stock.count.session'].create({'location_id': cls.wh.lot_stock_id.id})
        cls.operator = cls._join('Ana')
        cls.states = {s['code']: s['id'] for s in cls.operator.scanner_state()['product_states']}

    @classmethod
    def _line(cls, product, serial):
        return cls.env['rms.sage.stock.line'].sudo().create({
            'snapshot_id': cls.snapshot.id, 'is_current': True, 'warehouse_code': 'A.7',
            'article_code': product.default_code, 'model_code': product.default_code,
            'article_name': product.name, 'serial': serial, 'quantity': 1, 'product_id': product.id,
            'state': 'nuevo', 'match_state': 'ok'})

    @classmethod
    def _join(cls, name):
        return cls.Operator.browse(cls.Operator.scanner_join(cls.session.id, name)['operator']['id'])

    def _scan(self, code, operator=None):
        operator = operator or self.operator
        return self.Scan.scanner_register(operator.id, code, product_state_id=self.states['new'])

    def _suggested(self, operator=None):
        result = self._scan(LABEL, operator)
        self.assertEqual(result['scan']['match']['state'], 'suggested', result['message'])
        return self.Scan.browse(result['scan']['id'])

    # ------------------------------------------------------------------
    # Mejora 1: crear el producto sin cargar el histórico de la marca
    # ------------------------------------------------------------------

    def test_create_product_links_only_base_code_lines(self):
        brand = self.env['product.category'].create({'name': 'MEJDIC Marca Grande'})
        other_brand = self.env['product.category'].create({'name': 'MEJDIC Otra Marca'})
        Article = self.env['rms.sage.article']
        article = Article.create({'code': 'MGZ-100', 'name': 'Equipo grande', 'brand_categ_id': brand.id})
        Article.create({'code': '2M-MGZ-100', 'name': 'Equipo grande 2M', 'brand_categ_id': brand.id})
        snapshot = self.env['rms.sage.snapshot'].create({
            'name': 'Grande', 'brand_categ_id': brand.id, 'sage_company_code': '01', 'company_id': self.c1.id})
        snapshot_other = self.env['rms.sage.snapshot'].create({
            'name': 'Otra', 'brand_categ_id': other_brand.id, 'sage_company_code': '01', 'company_id': self.c1.id})
        Line = self.env['rms.sage.stock.line']

        def line(snap, code, serial):
            return Line.create({'snapshot_id': snap.id, 'warehouse_code': 'AL1', 'article_code': code,
                                'model_code': code, 'serial': serial, 'quantity': 1})

        same = line(snapshot, 'MGZ-100', 'S1') | line(snapshot, '2M-MGZ-100', 'S2') | line(snapshot, 'D-MGZ-100', 'S3')
        different = line(snapshot, 'MGZ-200', 'S4') | line(snapshot, 'OTRO-9', 'S5')
        other_brand_line = line(snapshot_other, 'MGZ-100', 'S6')
        template = self.env['rms.sage.product.prepare']._create_from_article(article, reference='MEJDIC-MGZ')
        Map = self.env['rms.sage.article.map']
        self.assertEqual(same.product_id.product_tmpl_id, template)
        self.assertFalse(different.product_id)
        self.assertFalse(other_brand_line.product_id)
        self.assertEqual(Map.search([('article_code', '=', 'MGZ100')]).product_tmpl_id, template)
        self.assertEqual(Map.search([('article_code', '=', '2MMGZ100')]).product_tmpl_id, template)
        self.assertFalse(Map.search([('article_code', '=', 'MGZ200')]))

    # ------------------------------------------------------------------
    # Mejora 2: cuál es el número bueno al confirmar
    # ------------------------------------------------------------------

    def test_confirm_keep_label_is_the_default(self):
        scan = self._suggested()
        done = scan.scanner_match_confirm(False, self.operator.id)
        self.assertEqual(done['status'], 'confirmed')
        self.assertEqual(scan.lot_name, READ)
        self.assertEqual(scan.sage_match_serial, SAGE)
        self.assertEqual(scan.serial_normalized, normalize_serial(READ))
        self.assertEqual(scan.message, '%s · %s ≈ Sage %s (confirmado por Ana)' % (self.fc.display_name, READ, SAGE))

    def test_confirm_keep_label_explicit(self):
        scan = self._suggested()
        scan.scanner_match_confirm(False, self.operator.id, keep='label')
        self.assertEqual(scan.lot_name, READ)
        self.assertEqual(scan.sage_match_serial, SAGE)

    def test_confirm_keep_sage(self):
        scan = self._suggested()
        done = scan.scanner_match_confirm(False, self.operator.id, keep='sage')
        self.assertEqual(done['status'], 'confirmed')
        self.assertEqual((scan.lot_name, scan.code), (SAGE, SAGE))
        self.assertEqual(scan.serial_normalized, normalize_serial(SAGE))
        self.assertEqual(scan.sage_match_state, 'confirmed')
        self.assertEqual(scan.sage_match_serial, SAGE)
        self.assertEqual(scan.sage_match_line_id, self.l_real)
        self.assertEqual(scan.product_id, self.fc)
        self.assertTrue(scan.is_new_lot)
        self.assertEqual(
            scan.message, '%s · %s (nº de Sage; se había leído %s; confirmado por Ana)' % (
                self.fc.display_name, SAGE, READ))
        self.assertEqual(done['scan']['lot_name'], SAGE)
        # La línea de Sage sigue contando como leída.
        self.assertEqual(self.operator.scanner_progress()['counted'], 1)
        self.env.invalidate_all()
        checklist = self.env['rms.sage.checklist'].search([('sage_line_id', '=', self.l_real.id)])
        self.assertTrue(checklist.counted)
        self.assertEqual(checklist.pending_qty, 0)

    def test_confirm_rejects_unknown_keep_value(self):
        scan = self._suggested()
        with self.assertRaises(UserError):
            scan.scanner_match_confirm(False, self.operator.id, keep='otro')
        self.assertEqual(scan.sage_match_state, 'suggested')

    def test_confirm_keep_sage_also_applies_to_peers(self):
        other = self._join('Luis')
        mine = self._suggested()
        theirs = self._suggested(other)
        mine.scanner_match_confirm(False, other.id, keep='sage')
        self.assertEqual(theirs.sage_match_state, 'confirmed')
        self.assertEqual(theirs.lot_name, SAGE)
        self.assertIn('se había leído %s' % READ, theirs.message)

    def test_confirm_keep_sage_links_existing_lot(self):
        lot = self.env['stock.lot'].create({'name': SAGE, 'product_id': self.fc.id, 'company_id': self.c1.id})
        scan = self._suggested()
        scan.scanner_match_confirm(False, self.operator.id, keep='sage')
        self.assertEqual(scan.lot_id, lot)
        self.assertFalse(scan.is_new_lot)

    # ------------------------------------------------------------------
    # Mejora 3: mayúsculas
    # ------------------------------------------------------------------

    def test_serial_matching_sage_is_stored_as_in_sage(self):
        result = self._scan('eayz01034')
        scan = self.Scan.browse(result['scan']['id'])
        self.assertEqual(scan.scan_type, 'serial')
        self.assertEqual(scan.product_id, self.fc)
        self.assertEqual(scan.lot_name, 'EAYZ01034')
        self.assertEqual(scan.code, 'EAYZ01034')
        self.assertEqual(scan.raw_code, 'eayz01034')

    def test_serial_unknown_in_sage_is_uppercased(self):
        self.operator.scanner_set_product(self.other.id)
        scan = self.Scan.browse(self._scan('zq9911ab')['scan']['id'])
        self.assertEqual(scan.scan_type, 'serial')
        self.assertEqual((scan.lot_name, scan.raw_code), ('ZQ9911AB', 'zq9911ab'))

    def test_unknown_code_assigned_later_is_uppercased(self):
        """Código tecleado en minúsculas sin producto elegido: al asignarle
        después el producto ("Elegir producto"), el nº de serie queda en
        mayúsculas y raw_code como se tecleó."""
        scan = self.Scan.browse(self._scan('zq7722cd')['scan']['id'])
        self.assertEqual(scan.scan_type, 'unknown')
        scan.scanner_assign_product(self.other.id)
        self.assertEqual(scan.scan_type, 'serial')
        self.assertEqual((scan.lot_name, scan.code, scan.raw_code), ('ZQ7722CD', 'ZQ7722CD', 'zq7722cd'))

    def test_serial_of_existing_lot_keeps_lot_name(self):
        self.env['stock.lot'].create({'name': 'Lot-Mixto-77', 'product_id': self.other.id, 'company_id': self.c1.id})
        scan = self.Scan.browse(self._scan('Lot-Mixto-77')['scan']['id'])
        self.assertEqual(scan.lot_name, 'Lot-Mixto-77')

    # ------------------------------------------------------------------
    # Mejora 4: producto elegido a mano = una lectura, salvo que se fije
    # ------------------------------------------------------------------

    def test_manual_product_valid_for_one_unknown_serial(self):
        self.operator.scanner_set_product(self.other.id)
        first = self.Scan.browse(self._scan('ZQ1111AA')['scan']['id'])
        self.assertEqual((first.scan_type, first.product_id), ('serial', self.other))
        self.assertFalse(self.operator.current_product_id)
        self.assertFalse(self.operator.product_explicit)
        second = self.Scan.browse(self._scan('ZQ2222BB')['scan']['id'])
        self.assertEqual(second.scan_type, 'unknown')
        self.assertFalse(second.product_id)

    def test_no_pin_product_is_used_once(self):
        """Sin chincheta: el producto elegido a mano vale para una sola
        lectura de un nº desconocido y la llamada antigua nunca lo fija."""
        self.operator.scanner_set_product(self.other.id)
        state = self.operator.scanner_toggle_pin()
        self.assertFalse(state['product_pinned'])
        self.assertFalse(self.operator.product_pinned)
        first = self.Scan.browse(self._scan('ZQ3333CC')['scan']['id'])
        self.assertEqual((first.scan_type, first.product_id), ('serial', self.other))
        self.assertFalse(self.operator.current_product_id)
        second = self.Scan.browse(self._scan('ZQ4444DD')['scan']['id'])
        self.assertNotEqual(second.product_id, self.other)

    def test_sony_part_number_chosen_in_scanner_is_learned(self):
        """Elegir producto para un nº de pieza Sony leído en el escáner lo
        aprende como código del producto en vez de dar error."""
        result = self._scan('P95488450P')
        scan = self.Scan.browse(result['scan']['id'])
        if scan.scan_type != 'unknown':
            self.skipTest('El código no queda como desconocido en esta base')
        scan.scanner_assign_product(self.other.id)
        self.assertEqual((scan.scan_type, scan.product_id, scan.quantity), ('product_ref', self.other, 0.0))
        self.assertTrue(self.env['rms.product.scan.alias'].search_count([
            ('product_tmpl_id', '=', self.other.product_tmpl_id.id), ('code', '=', 'P95488450P')]))
        again = self.Scan.browse(self._scan('P95488450P')['scan']['id'])
        self.assertEqual(again.product_id, self.other)

    def test_old_pinned_flag_is_ignored(self):
        """Un operario que quedó fijado antes del cambio se comporta como sin fijar."""
        self.operator.scanner_set_product(self.other.id)
        self.operator.product_pinned = True
        self.assertFalse(self.operator._scanner_state()['product_pinned'])
        self._scan('ZQ5555EE')
        self.assertFalse(self.operator.current_product_id)

    def test_product_read_by_gun_is_not_consumed(self):
        self._scan('MD-OTRO')
        self.assertEqual(self.operator.current_product_id, self.other)
        for code in ('ZQ5555EE', 'ZQ6666FF'):
            scan = self.Scan.browse(self._scan(code)['scan']['id'])
            self.assertEqual(scan.product_id, self.other)
        self.assertEqual(self.operator.current_product_id, self.other)

    def test_serial_known_by_sage_unchanged(self):
        self.operator.scanner_set_product(self.other.id)
        scan = self.Scan.browse(self._scan('EAYZ01034')['scan']['id'])
        self.assertEqual((scan.scan_type, scan.product_id), ('serial', self.fc))
        # Como hoy: el producto pasa a ser el del equipo reconocido por Sage.
        self.assertEqual(self.operator.current_product_id, self.fc)
        self.assertFalse(self.operator.product_explicit)
