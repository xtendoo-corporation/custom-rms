from datetime import date
from unittest.mock import patch

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestSiiDefaults(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dua_taxes = cls.env["account.tax"].create(
            {"name": "DUA test", "amount": 21, "type_tax_use": "purchase"}
        )

    def _dua(self):
        """Marca como 'DUA' el impuesto de prueba (sin depender del plan l10n_es)."""
        dua_taxes = self.dua_taxes

        def _get_taxes_from_xmlids(company, xmlids):
            return dua_taxes

        return patch.object(
            type(self.env["res.company"]),
            "_get_taxes_from_xmlids",
            _get_taxes_from_xmlids,
        )

    def _invoice(self, move_type, taxes=None, **kw):
        vals = {
            "move_type": move_type,
            "partner_id": self.partner_a.id,
            "invoice_date": date(2026, 8, 4),
            "date": date(2026, 8, 4),
            "invoice_line_ids": [
                (
                    0,
                    0,
                    {
                        "name": "Línea que NO debe ir al SII",
                        "price_unit": 100,
                        "tax_ids": [(6, 0, (taxes or self.env["account.tax"]).ids)],
                    },
                )
            ],
        }
        vals.update(kw)
        return self.env["account.move"].create(vals)

    def test_description_defaults(self):
        self.assertEqual(
            self._invoice("in_invoice").sii_description,
            "Adquisición de bienes y servicios",
        )
        self.assertEqual(
            self._invoice("out_invoice").sii_description,
            "Venta de equipos y servicios audiovisuales",
        )
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes)
            self.assertEqual(dua.sii_description, "Importación de mercancías (DUA)")

    def test_description_manual_is_kept(self):
        inv = self._invoice("in_invoice", sii_description="Texto manual")
        self.assertEqual(inv.sii_description, "Texto manual")
        inv.invoice_line_ids.name = "Otra línea"
        self.assertEqual(inv.sii_description, "Texto manual")

    def test_registration_date(self):
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes)
            self.assertEqual(dua._get_account_registration_date(), date(2026, 8, 4))
            # ya enviada: se respeta la fecha guardada
            dua.sii_account_registration_date = date(2026, 8, 6)
            self.assertEqual(dua._get_account_registration_date(), date(2026, 8, 6))
        # resto de facturas: comportamiento estándar (hoy)
        normal = self._invoice("in_invoice")
        self.assertEqual(
            normal._get_account_registration_date(), self.env.cr.now().date()
        )
