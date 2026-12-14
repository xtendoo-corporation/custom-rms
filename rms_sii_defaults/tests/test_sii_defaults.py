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

    # --- Descripción automática «S/FRA <nº> <proveedor>» (facturas recibidas) ---

    def test_supplier_description_auto(self):
        inv = self._invoice("in_invoice", ref="53009")
        self.assertEqual(inv.sii_description, "S/FRA 53009 partner_a")
        refund = self._invoice("in_refund", ref="AB-1")
        self.assertEqual(refund.sii_description, "S/FRA AB-1 partner_a")

    def test_supplier_description_dua_mrn(self):
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref="26ES002801I10T5WR1")
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_a")

    def test_supplier_description_recomputes(self):
        inv = self._invoice("in_invoice")
        self.assertEqual(inv.sii_description, "Adquisición de bienes y servicios")
        inv.ref = "111"
        self.assertEqual(inv.sii_description, "S/FRA 111 partner_a")
        inv.ref = "222"
        self.assertEqual(inv.sii_description, "S/FRA 222 partner_a")
        inv.partner_id = self.partner_b
        self.assertEqual(inv.sii_description, "S/FRA 222 partner_b")
        inv.ref = False
        self.assertEqual(inv.sii_description, "Adquisición de bienes y servicios")

    def test_supplier_description_manual_is_kept(self):
        inv = self._invoice("in_invoice", ref="1", sii_description="Texto manual")
        self.assertEqual(inv.sii_description, "Texto manual")
        inv.ref = "2"
        inv.partner_id = self.partner_b
        self.assertEqual(inv.sii_description, "Texto manual")

    def test_supplier_description_posted_or_sent_is_kept(self):
        inv = self._invoice("in_invoice", ref="1")
        self.assertEqual(inv.sii_description, "S/FRA 1 partner_a")
        inv.action_post()
        inv.ref = "2"
        self.assertEqual(inv.sii_description, "S/FRA 1 partner_a")
        # renombrar el proveedor no reescribe facturas contabilizadas
        old = self._invoice("in_invoice")
        self.assertEqual(old.sii_description, "Adquisición de bienes y servicios")
        old.action_post()
        self.partner_a.name = "Otro nombre"
        self.assertEqual(old.sii_description, "Adquisición de bienes y servicios")

    def test_supplier_description_aeat_partner_falls_back(self):
        aeat = self.env["res.partner"].create(
            {"name": "AEAT", "vat": "ESQ2826000H", "country_id": self.env.ref("base.es").id}
        )
        with self._dua():
            dua = self._invoice(
                "in_invoice", self.dua_taxes, ref="26ES0028", partner_id=aeat.id
            )
            self.assertEqual(dua.sii_description, "Importación de mercancías (DUA)")

    def test_supplier_description_clean_and_truncated(self):
        inv = self._invoice("in_invoice", ref="A\n  B")
        self.assertEqual(inv.sii_description, "S/FRA A B partner_a")
        inv.ref = "X" * 600
        self.assertEqual(len(inv.sii_description), 500)

    def test_sales_unchanged(self):
        inv = self._invoice("out_invoice", ref="9")
        self.assertEqual(
            inv.sii_description, "Venta de equipos y servicios audiovisuales"
        )

    # --- DUA: proveedor original por «MRN/DUA asociado» de la factura del exportador ---

    MRN = "26ES002801I10T5WR1"

    def test_dua_description_original_supplier(self):
        self._invoice("in_invoice", ref="53009", partner_id=self.partner_b.id, rms_dua_mrn=self.MRN)
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN)
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_b")

    def test_dua_description_original_supplier_normalized(self):
        exporter = self._invoice("in_invoice", ref="1", partner_id=self.partner_b.id, rms_dua_mrn=" 26es002801 i10t5wr1 ")
        self.assertEqual(exporter.rms_dua_mrn, self.MRN)
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN.lower())
            self.assertEqual(dua.sii_description, f"S/FRA {self.MRN.lower()} partner_b")

    def test_dua_description_aeat_with_exporter(self):
        aeat = self.env["res.partner"].create(
            {"name": "AEAT", "vat": "ESQ2826000H", "country_id": self.env.ref("base.es").id}
        )
        self._invoice("in_invoice", ref="181419", partner_id=self.partner_b.id, rms_dua_mrn=self.MRN)
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN, partner_id=aeat.id)
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_b")

    def test_dua_description_no_exporter_keeps_current(self):
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN)
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_a")

    def test_dua_description_several_exporters(self):
        # mismo proveedor en dos facturas: sigue siendo uno solo
        for ref in ("1", "2"):
            self._invoice("in_invoice", ref=ref, partner_id=self.partner_b.id, rms_dua_mrn=self.MRN)
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN)
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_b")
        # proveedores distintos: no se inventa, texto de siempre
        self._invoice("in_invoice", ref="3", partner_id=self.partner_a.id, rms_dua_mrn=self.MRN)
        with self._dua():
            dua2 = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN, partner_id=self.partner_a.id)
            self.assertEqual(dua2.sii_description, "S/FRA 26ES002801I10T5WR1 partner_a")

    def test_dua_description_other_company_ignored(self):
        other = self.setup_other_company()
        company2 = other["company"]
        self._invoice(
            "in_invoice",
            ref="1",
            partner_id=self.partner_b.id,
            rms_dua_mrn=self.MRN,
            company_id=company2.id,
            journal_id=other["default_journal_purchase"].id,
        )
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN)
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_a")

    def test_dua_description_updates_when_exporter_annotated_later(self):
        with self._dua():
            dua = self._invoice("in_invoice", self.dua_taxes, ref=self.MRN)
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_a")
            exporter = self._invoice("in_invoice", ref="53009", partner_id=self.partner_b.id)
            exporter.rms_dua_mrn = self.MRN
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_b")
            # al quitar el MRN vuelve al de siempre
            exporter.rms_dua_mrn = False
            self.assertEqual(dua.sii_description, "S/FRA 26ES002801I10T5WR1 partner_a")

    def test_dua_description_manual_and_posted_kept(self):
        self._invoice("in_invoice", ref="1", partner_id=self.partner_b.id, rms_dua_mrn=self.MRN)
        with self._dua():
            manual = self._invoice(
                "in_invoice", self.dua_taxes, ref=self.MRN, sii_description="Texto manual"
            )
            self.assertEqual(manual.sii_description, "Texto manual")
            posted = self._invoice("in_invoice", self.dua_taxes, ref="OTRO")
            self.assertEqual(posted.sii_description, "S/FRA OTRO partner_a")
            posted.action_post()
            posted.ref = self.MRN
            self.assertEqual(posted.sii_description, "S/FRA OTRO partner_a")

    def test_mrn_not_copied(self):
        exporter = self._invoice("in_invoice", ref="1", rms_dua_mrn=self.MRN)
        self.assertFalse(exporter.copy().rms_dua_mrn)
