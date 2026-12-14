from datetime import date
from unittest.mock import patch

from odoo import fields
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestSiiAuto(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write({"sii_enabled": True, "sii_method": "manual"})
        cls.company_data["default_journal_sale"].sii_enabled = True
        cls.company_data["default_journal_purchase"].sii_enabled = True
        cls.partner_a.write({"vat": "ES12345678Z", "country_id": cls.env.ref("base.es").id})
        cls.dua_taxes = cls.env["account.tax"].create(
            {"name": "DUA test", "amount": 21, "type_tax_use": "purchase"}
        )

    def _invoice(self, move_type="out_invoice", taxes=None, post=True):
        move = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": self.partner_a.id,
                "invoice_date": date(2026, 8, 4),
                "date": date(2026, 8, 4),
                "ref": "REF-1",
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Línea",
                            "price_unit": 100,
                            "tax_ids": [(6, 0, (taxes or self.env["account.tax"]).ids)],
                        },
                    )
                ],
            }
        )
        if post:
            move.action_post()
        return move

    def test_status_flow(self):
        move = self._invoice(post=False)
        self.assertEqual(move.rms_sii_status, "na", "borrador: no aplica")
        move.action_post()
        self.assertEqual(move.rms_sii_status, "not_sent")
        move.sii_send_date = fields.Datetime.now()
        self.assertEqual(move.rms_sii_status, "queued")
        move.write({"sii_send_date": False, "aeat_send_failed": True})
        self.assertEqual(move.rms_sii_status, "error")
        move.write({"aeat_send_failed": False, "aeat_state": "sent"})
        self.assertEqual(move.rms_sii_status, "sent")
        move.aeat_state = "sent_modified"
        self.assertEqual(move.rms_sii_status, "modified")
        move.aeat_state = "sent_w_errors"
        self.assertEqual(move.rms_sii_status, "sent_w_errors")
        move.aeat_state = "cancelled"
        self.assertEqual(move.rms_sii_status, "cancelled")

    def test_status_na_when_sii_disabled(self):
        move = self._invoice()
        self.assertEqual(move.rms_sii_status, "not_sent")
        self.company.sii_enabled = False
        self.assertEqual(move.rms_sii_status, "na")

    def test_not_sent_filter_matches(self):
        move = self._invoice()
        found = self.env["account.move"].search(
            [("rms_sii_status", "=", "not_sent"), ("id", "=", move.id)]
        )
        self.assertEqual(found, move)

    def test_cron_does_nothing_in_manual_method(self):
        move = self._invoice()
        self.env["account.move"]._cron_rms_sii_schedule_pending()
        self.assertFalse(move.sii_send_date)
        self.assertEqual(move.rms_sii_status, "not_sent")

    def test_cron_schedules_sales_and_purchases_once(self):
        sale = self._invoice("out_invoice")
        purchase = self._invoice("in_invoice")
        failed = self._invoice("out_invoice")
        failed.aeat_send_failed = True
        sent = self._invoice("out_invoice")
        sent.aeat_state = "sent"
        self.company.sii_method = "auto"
        count = self.env["account.move"]._cron_rms_sii_schedule_pending()
        self.assertGreaterEqual(count, 2)
        self.assertTrue(sale.sii_send_date)
        self.assertTrue(purchase.sii_send_date)
        self.assertEqual(sale.rms_sii_status, "queued")
        self.assertEqual(purchase.rms_sii_status, "queued")
        # lo que falló se revisa a mano y lo enviado no se toca
        self.assertFalse(failed.sii_send_date)
        self.assertEqual(failed.rms_sii_status, "error")
        self.assertEqual(sent.rms_sii_status, "sent")
        # segunda pasada: no reprograma
        send_date = sale.sii_send_date
        self.env["account.move"]._cron_rms_sii_schedule_pending()
        self.assertEqual(sale.sii_send_date, send_date)

    def test_cron_includes_dua(self):
        dua_taxes = self.dua_taxes

        def _get_taxes_from_xmlids(company, xmlids):
            return dua_taxes

        with patch.object(
            type(self.env["res.company"]),
            "_get_taxes_from_xmlids",
            _get_taxes_from_xmlids,
        ):
            normal = self._invoice("in_invoice")
            self.company.sii_method = "auto"
            self.env["account.move"]._cron_rms_sii_schedule_pending()
            self.assertTrue(normal.sii_send_date)

    def test_response_stamps_sent_date(self):
        move = self._invoice("out_invoice")
        vals = move._get_sii_response_line_vals({"EstadoRegistro": "Correcto"}, "CSV1")
        self.assertEqual(vals["aeat_state"], "sent")
        self.assertTrue(vals["rms_sii_sent_date"])
        move.write(vals)
        self.assertEqual(move.rms_sii_status, "sent")
        error = move._get_sii_response_line_vals(
            {
                "EstadoRegistro": "Incorrecto",
                "CodigoErrorRegistro": 1,
                "DescripcionErrorRegistro": "KO",
            },
            "CSV2",
        )
        self.assertTrue(error["aeat_send_failed"])
        self.assertTrue(error["rms_sii_sent_date"])
