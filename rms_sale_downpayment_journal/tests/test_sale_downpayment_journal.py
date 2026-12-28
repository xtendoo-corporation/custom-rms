# Copyright 2026 Xtendoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import re

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from odoo.addons.sale.tests.common import TestSaleCommon


@tagged("-at_install", "post_install")
class TestSaleDownpaymentJournal(TestSaleCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data_2 = cls.setup_other_company()
        cls.company_1 = cls.company_data["company"]
        cls.company_2 = cls.company_data_2["company"]
        cls.journal_ac_1 = cls._create_downpayment_journal(cls.company_1)
        cls.journal_ac_2 = cls._create_downpayment_journal(cls.company_2)
        cls.company_1.downpayment_journal_id = cls.journal_ac_1
        cls.company_2.downpayment_journal_id = cls.journal_ac_2
        cls.sale_order = cls._create_confirmed_order(cls.company_data)

    @classmethod
    def _create_downpayment_journal(cls, company):
        return cls.env["account.journal"].create(
            {
                "name": "Down payment invoices",
                "code": "AC",
                "type": "sale",
                "sequence": 100,
                "company_id": company.id,
            }
        )

    @classmethod
    def _create_confirmed_order(cls, company_data):
        company = company_data["company"]
        order = (
            cls.env["sale.order"]
            .with_company(company)
            .create(
                {
                    "partner_id": cls.partner_a.id,
                    "company_id": company.id,
                    "order_line": [
                        Command.create(
                            {
                                "product_id": company_data["product_order_no"].id,
                                "product_uom_qty": 2,
                                "price_unit": 500.0,
                                "tax_ids": False,
                            }
                        )
                    ],
                }
            )
        )
        order.action_confirm()
        return order

    def _create_invoices(self, orders, **wizard_values):
        """Run the standard invoicing wizard on ``orders`` and return the new
        invoices."""
        previous_invoices = orders.invoice_ids
        wizard = (
            self.env["sale.advance.payment.inv"]
            .with_context(
                active_model="sale.order",
                active_ids=orders.ids,
                active_id=orders[:1].id,
            )
            .create(wizard_values)
        )
        wizard.create_invoices()
        return orders.invoice_ids - previous_invoices

    def _create_downpayment(self, order, percentage):
        return self._create_invoices(
            order, advance_payment_method="percentage", amount=percentage
        )

    def test_percentage_downpayment_uses_downpayment_journal(self):
        invoice = self._create_downpayment(self.sale_order, 30)
        self.assertEqual(invoice.journal_id, self.journal_ac_1)
        self.assertAlmostEqual(invoice.amount_total, 300.0)

    def test_fixed_downpayment_uses_downpayment_journal(self):
        invoice = self._create_invoices(
            self.sale_order, advance_payment_method="fixed", fixed_amount=250.0
        )
        self.assertEqual(invoice.journal_id, self.journal_ac_1)
        self.assertAlmostEqual(invoice.amount_total, 250.0)

    def test_sale_order_journal_is_not_written(self):
        self._create_downpayment(self.sale_order, 30)
        self.assertFalse(self.sale_order.journal_id)

    def test_final_invoice_deducts_partial_downpayment(self):
        downpayment = self._create_downpayment(self.sale_order, 30)
        downpayment.action_post()
        final_invoice = self._create_invoices(self.sale_order)
        self.assertEqual(
            final_invoice.journal_id, self.company_data["default_journal_sale"]
        )
        self.assertAlmostEqual(final_invoice.amount_total, 700.0)
        deduction = final_invoice.invoice_line_ids.filtered(
            lambda line: line.is_downpayment and line.display_type == "product"
        )
        self.assertEqual(len(deduction), 1)
        self.assertAlmostEqual(deduction.price_subtotal, -300.0)
        # Standard Odoo names the deduction after the posted down payment
        # invoice: its reference and its date.
        self.assertIn(downpayment.payment_reference, deduction.name)
        self.assertIn(downpayment.name, deduction.name)

    def test_full_downpayment_leaves_final_invoice_at_zero(self):
        downpayment = self._create_downpayment(self.sale_order, 100)
        downpayment.action_post()
        self.assertEqual(downpayment.journal_id, self.journal_ac_1)
        final_invoice = self._create_invoices(self.sale_order)
        self.assertEqual(
            final_invoice.journal_id, self.company_data["default_journal_sale"]
        )
        self.assertTrue(final_invoice.currency_id.is_zero(final_invoice.amount_total))
        final_invoice.action_post()
        self.assertEqual(final_invoice.state, "posted")

    def test_regular_invoice_keeps_default_journal(self):
        invoice = self._create_invoices(self.sale_order)
        self.assertEqual(invoice.journal_id, self.company_data["default_journal_sale"])

    def test_accounting_invoice_keeps_default_journal(self):
        invoice = self.init_invoice("out_invoice", products=self.product_a)
        self.assertEqual(invoice.journal_id, self.company_data["default_journal_sale"])

    def test_downpayment_uses_journal_of_order_company(self):
        order_2 = self._create_confirmed_order(self.company_data_2)
        self.assertEqual(self.env.company, self.company_1)
        allowed_companies = (self.company_1 + self.company_2).ids
        self.env = self.env(
            context=dict(self.env.context, allowed_company_ids=allowed_companies)
        )
        invoice_1 = self._create_downpayment(self.sale_order, 20)
        invoice_2 = self._create_downpayment(order_2, 20)
        self.assertEqual(invoice_1.journal_id, self.journal_ac_1)
        self.assertEqual(invoice_2.journal_id, self.journal_ac_2)
        self.assertEqual(invoice_2.company_id, self.company_2)

    def test_missing_downpayment_journal_raises(self):
        self.company_1.downpayment_journal_id = False
        with self.assertRaisesRegex(UserError, re.escape(self.company_1.name)):
            self._create_downpayment(self.sale_order, 30)
        self.assertFalse(self.sale_order.invoice_ids)

    def test_downpayment_credit_note_stays_in_downpayment_journal(self):
        downpayment = self._create_downpayment(self.sale_order, 30)
        downpayment.action_post()
        reversal_form = Form(
            self.env["account.move.reversal"].with_context(
                active_model="account.move", active_ids=downpayment.ids
            )
        )
        reversal_form.reason = "Down payment refund"
        reversal_form.save().refund_moves()
        credit_note = downpayment.reversal_move_ids
        self.assertEqual(credit_note.move_type, "out_refund")
        self.assertEqual(credit_note.journal_id, self.journal_ac_1)

    def test_downpayment_journal_must_be_sale_journal_of_company(self):
        with self.assertRaises(ValidationError):
            self.company_1.downpayment_journal_id = self.journal_ac_2
        with self.assertRaises(ValidationError):
            self.company_1.downpayment_journal_id = self.company_data[
                "default_journal_purchase"
            ]

    def test_settings_edit_company_journal(self):
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(settings.downpayment_journal_id, self.journal_ac_1)
        new_journal = self.journal_ac_1.copy({"code": "AC2"})
        settings.downpayment_journal_id = new_journal
        settings.execute()
        self.assertEqual(self.company_1.downpayment_journal_id, new_journal)
