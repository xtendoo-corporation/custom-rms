from datetime import timedelta

from odoo import Command, fields
from odoo.tests import tagged

from .common import DeliveryCheckCommon

DELIVERY = 'rms_stock_delivery_check.report_deposit_delivery'
RETURN = 'rms_stock_delivery_check.report_deposit_return'


@tagged('post_install', '-at_install')
class TestDepositLegacy(DeliveryCheckCommon):
    """Depósito heredado (carga inicial): ficha hecha, sin albaranes; el stock real está en la ubicación del cliente."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.since = fields.Datetime.now() - timedelta(days=40)
        cls.place = cls.env['stock.location'].create({
            'name': 'Casa heredada', 'usage': 'internal', 'location_id': cls.customers.id,
            'company_id': cls.company.id})

    def _legacy(self, serials=('LEG-1', 'LEG-2'), place=None):
        place = place or self.place
        for name in serials:
            lot = self._lot(self.galaxy, name, location=place)
            lot.quant_ids.write({'in_date': self.since})
        return self.env['stock.cession'].create({
            'partner_id': self.partner.id, 'location_src_id': self.stock.id, 'location_dest_id': place.id,
            'company_id': self.company.id, 'state': 'done'})

    def _html(self, ref, cession, data=None):
        html, _fmt = self.env['ir.actions.report']._render_qweb_html(ref, cession.ids, data=data)
        return html.decode()

    def test_rows_report_and_return(self):
        legacy = self._legacy()
        self.assertEqual(sorted(r['lot'].name for r in legacy._rms_open_rows()), ['LEG-1', 'LEG-2'])
        self.assertEqual(legacy.rms_out_count, 2)
        self.assertEqual(legacy.rms_deposit_state, 'out')
        self.assertGreaterEqual(legacy.rms_days_out, 40)
        html = self._html(DELIVERY, legacy)
        for text in ('LEG-1', 'LEG-2', 'Fecha de entrega'):
            self.assertIn(text, html)
        # vuelta con pistola
        legacy.with_user(self.operator).action_rms_register_return()
        back = legacy.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self.assertEqual(self._scan(back, 'LEG-1').result, 'ok')
        self.assertEqual(self._scan(back, 'LEG-2').result, 'ok')
        back.with_user(self.operator).rms_check_finish()
        back.with_user(self.operator).rms_check_validate()
        self.assertEqual(back.state, 'done')
        self.assertEqual(legacy.rms_out_count, 0)
        self.assertEqual(legacy.rms_deposit_state, 'returned')
        # el informe de devolución no falla sin albarán de salida y trae la fecha heredada
        html = self._html(RETURN, legacy)
        self.assertIn('LEG-1', html)
        self.assertIn('Documento de devolución', html)

    def test_no_quants(self):
        legacy = self._legacy(serials=())
        self.assertEqual(legacy._rms_open_rows(), [])
        self.assertEqual(legacy.rms_out_count, 0)
        self.assertEqual(legacy.rms_deposit_state, 'closed')
        self.assertTrue(self._html(DELIVERY, legacy))
        self.assertTrue(self._html(RETURN, legacy))

    def test_sibling_new_deposit_not_counted_twice(self):
        legacy = self._legacy()
        self._lot(self.galaxy, 'NEW-1')
        Cession = self.env['stock.cession'].with_user(self.operator)
        new = Cession.create({
            'partner_id': self.partner.id, 'location_src_id': self.stock.id, 'location_dest_id': self.place.id,
            'company_id': self.company.id,
            'rms_line_ids': [Command.create({'product_id': self.galaxy.id, 'quantity': 1})]})
        new.action_rms_prepare_out()
        out = new.picking_id
        self.assertEqual(self._scan(out, 'NEW-1').result, 'ok')
        out.with_user(self.operator).rms_check_finish()
        out.with_user(self.operator).rms_check_validate()
        self.assertEqual(new.rms_deposit_state, 'out')
        self.assertEqual([r['lot'].name for r in new._rms_open_rows()], ['NEW-1'])
        self.assertEqual(sorted(r['lot'].name for r in legacy._rms_open_rows()), ['LEG-1', 'LEG-2'])
        self.assertEqual(legacy.rms_out_count, 2)
