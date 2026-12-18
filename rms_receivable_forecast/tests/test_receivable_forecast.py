from datetime import timedelta

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestReceivableForecast(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.receivable_account = cls.company_data["default_account_receivable"]
        cls.revenue_account = cls.company_data["default_account_revenue"]
        cls.bank_journal = cls.company_data["default_journal_bank"]
        cls.misc_journal = cls.company_data["default_journal_misc"]
        cls.bridge_account = cls.env["account.account"].create(
            {
                "name": "Cuenta puente de compensación",
                "code": "555900",
                "account_type": "asset_current",
                "reconcile": True,
                "receivable_forecast_bridge": True,
            }
        )

    def setUp(self):
        super().setUp()
        self.env.cr.execute("SELECT CURRENT_DATE")
        self.db_today = self.env.cr.fetchone()[0]

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _forecast_lines(self, moves, env=None):
        self.env.flush_all()
        forecast_model = (env or self.env)["receivable.forecast"]
        return forecast_model.search([("move_id", "in", moves.ids)])

    def _create_entry(self, journal, line_vals, post=True):
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "journal_id": journal.id,
                "date": self.db_today,
                "line_ids": [Command.create(vals) for vals in line_vals],
            }
        )
        if post:
            move.action_post()
        return move

    def _receivable_entry(self, amount, date_maturity=None, journal=None):
        """Asiento que deja ``amount`` pendiente en la cuenta a cobrar."""
        receivable_vals = {
            "account_id": self.receivable_account.id,
            "partner_id": self.partner_a.id,
            "debit": max(amount, 0.0),
            "credit": max(-amount, 0.0),
        }
        if date_maturity:
            receivable_vals["date_maturity"] = date_maturity
        counterpart_vals = {
            "account_id": self.revenue_account.id,
            "debit": max(-amount, 0.0),
            "credit": max(amount, 0.0),
        }
        return self._create_entry(
            journal or self.misc_journal, [receivable_vals, counterpart_vals]
        )

    def _settle_invoice(self, invoice, amount):
        """Concilia ``amount`` de la factura contra un cobro manual."""
        settlement = self._receivable_entry(-amount)
        (invoice.line_ids + settlement.line_ids).filtered(
            lambda line: line.account_id == self.receivable_account
        ).reconcile()
        return settlement

    # ------------------------------------------------------------------
    # Tipos de partida
    # ------------------------------------------------------------------

    def test_posted_invoice_is_pending_invoice(self):
        invoice = self._create_invoice_one_line(price_unit=1000.0, post=True)

        forecast = self._forecast_lines(invoice)

        self.assertEqual(len(forecast), 1, "Solo debe salir la línea a cobrar")
        receivable_line = invoice.line_ids.filtered(
            lambda line: line.account_id == self.receivable_account
        )
        self.assertRecordValues(
            forecast,
            [
                {
                    "move_line_id": receivable_line.id,
                    "move_name": invoice.name,
                    "partner_id": self.partner_a.id,
                    "account_id": self.receivable_account.id,
                    "journal_id": invoice.journal_id.id,
                    "company_id": invoice.company_id.id,
                    "currency_id": invoice.company_id.currency_id.id,
                    "forecast_type": "invoice",
                    "amount_original": invoice.amount_total,
                    "amount_residual": invoice.amount_total,
                    "date_maturity": receivable_line.date_maturity,
                }
            ],
        )

    def test_draft_and_cancelled_invoices_are_excluded(self):
        draft_invoice = self._create_invoice_one_line(price_unit=100.0)
        cancelled_invoice = self._create_invoice_one_line(price_unit=100.0)
        cancelled_invoice.button_cancel()

        self.assertFalse(self._forecast_lines(draft_invoice + cancelled_invoice))

    def test_partially_paid_invoice_shows_residual(self):
        invoice = self._create_invoice_one_line(price_unit=1000.0, post=True)
        self._settle_invoice(invoice, 400.0)

        forecast = self._forecast_lines(invoice)

        self.assertRecordValues(
            forecast,
            [
                {
                    "forecast_type": "invoice",
                    "amount_original": invoice.amount_total,
                    "amount_residual": invoice.amount_total - 400.0,
                }
            ],
        )

    def test_fully_paid_invoice_is_excluded(self):
        invoice = self._create_invoice_one_line(price_unit=1000.0, post=True)
        settlement = self._settle_invoice(invoice, invoice.amount_total)

        self.assertEqual(invoice.payment_state, "paid")
        self.assertFalse(self._forecast_lines(invoice + settlement))

    def test_refund_is_pending_refund(self):
        refund = self._create_invoice_one_line(
            move_type="out_refund", price_unit=250.0, post=True
        )

        forecast = self._forecast_lines(refund)

        self.assertRecordValues(
            forecast,
            [{"forecast_type": "refund", "amount_residual": -refund.amount_total}],
        )

    def test_bank_receipt_without_invoice_is_advance(self):
        receipt = self._receivable_entry(-500.0, journal=self.bank_journal)

        forecast = self._forecast_lines(receipt)

        self.assertRecordValues(
            forecast,
            [
                {
                    "forecast_type": "advance",
                    "amount_residual": -500.0,
                    "is_overdue": False,
                    "days_overdue": 0,
                }
            ],
        )

    def test_bank_entry_with_positive_residual_is_other(self):
        """Una devolución al cliente desde el banco no es un anticipo."""
        bank_refund = self._receivable_entry(300.0, journal=self.bank_journal)

        forecast = self._forecast_lines(bank_refund)

        self.assertRecordValues(
            forecast, [{"forecast_type": "other", "amount_residual": 300.0}]
        )

    def test_manual_entry_is_other(self):
        opening = self._receivable_entry(700.0)

        forecast = self._forecast_lines(opening)

        self.assertRecordValues(
            forecast, [{"forecast_type": "other", "amount_residual": 700.0}]
        )

    def test_bridge_account_entry_is_compensation(self):
        compensation = self._create_entry(
            self.misc_journal,
            [
                {
                    "account_id": self.bridge_account.id,
                    "partner_id": self.partner_a.id,
                    "debit": 150.0,
                },
                {"account_id": self.revenue_account.id, "credit": 150.0},
            ],
        )

        forecast = self._forecast_lines(compensation)

        self.assertRecordValues(
            forecast,
            [
                {
                    "account_id": self.bridge_account.id,
                    "forecast_type": "compensation",
                    "amount_residual": 150.0,
                }
            ],
        )

    def test_reconciled_bridge_entries_are_excluded(self):
        bridge_vals = {
            "account_id": self.bridge_account.id,
            "partner_id": self.partner_a.id,
        }
        opening = self._create_entry(
            self.misc_journal,
            [
                dict(bridge_vals, debit=150.0),
                {"account_id": self.revenue_account.id, "credit": 150.0},
            ],
        )
        closing = self._create_entry(
            self.misc_journal,
            [
                dict(bridge_vals, credit=150.0),
                {"account_id": self.revenue_account.id, "debit": 150.0},
            ],
        )
        (opening.line_ids + closing.line_ids).filtered(
            lambda line: line.account_id == self.bridge_account
        ).reconcile()

        self.assertFalse(self._forecast_lines(opening + closing))

    # ------------------------------------------------------------------
    # Vencimientos
    # ------------------------------------------------------------------

    def test_past_due_amount_is_overdue(self):
        entry = self._receivable_entry(
            200.0, date_maturity=self.db_today - timedelta(days=10)
        )

        forecast = self._forecast_lines(entry)

        self.assertRecordValues(forecast, [{"is_overdue": True, "days_overdue": 10}])

    def test_future_due_amount_is_not_overdue(self):
        entry = self._receivable_entry(
            200.0, date_maturity=self.db_today + timedelta(days=10)
        )

        forecast = self._forecast_lines(entry)

        self.assertRecordValues(forecast, [{"is_overdue": False, "days_overdue": 0}])

    def test_amount_due_today_is_not_overdue(self):
        entry = self._receivable_entry(200.0, date_maturity=self.db_today)

        forecast = self._forecast_lines(entry)

        self.assertRecordValues(forecast, [{"is_overdue": False, "days_overdue": 0}])

    def test_customer_credit_is_never_overdue(self):
        entry = self._receivable_entry(
            -200.0, date_maturity=self.db_today - timedelta(days=10)
        )

        forecast = self._forecast_lines(entry)

        self.assertRecordValues(forecast, [{"is_overdue": False, "days_overdue": 0}])

    # ------------------------------------------------------------------
    # Acciones
    # ------------------------------------------------------------------

    def test_action_open_move(self):
        invoice = self._create_invoice_one_line(price_unit=100.0, post=True)

        action = self._forecast_lines(invoice).action_open_move()

        self.assertEqual(action["type"], "ir.actions.act_window")
        self.assertEqual(action["res_model"], "account.move")
        self.assertEqual(action["res_id"], invoice.id)
        self.assertEqual(action["view_mode"], "form")

    def test_action_open_move_requires_single_record(self):
        invoices = self._create_invoice_one_line(
            price_unit=100.0, post=True
        ) + self._create_invoice_one_line(price_unit=200.0, post=True)

        with self.assertRaises(ValueError):
            self._forecast_lines(invoices).action_open_move()

    # ------------------------------------------------------------------
    # Cuenta puente
    # ------------------------------------------------------------------

    def test_bridge_account_requires_reconcile_on_create(self):
        with self.assertRaises(ValidationError):
            self.env["account.account"].create(
                {
                    "name": "Puente sin conciliación",
                    "code": "555901",
                    "account_type": "asset_current",
                    "reconcile": False,
                    "receivable_forecast_bridge": True,
                }
            )

    def test_bridge_account_cannot_disable_reconcile(self):
        with self.assertRaises(ValidationError):
            self.bridge_account.reconcile = False

    def test_regular_account_without_reconcile_is_allowed(self):
        account = self.env["account.account"].create(
            {
                "name": "Cuenta normal",
                "code": "555902",
                "account_type": "asset_current",
                "reconcile": False,
            }
        )

        self.assertFalse(account.receivable_forecast_bridge)

    # ------------------------------------------------------------------
    # Seguridad
    # ------------------------------------------------------------------

    def test_invoicing_user_can_read_forecast(self):
        invoice = self._create_invoice_one_line(price_unit=100.0, post=True)
        invoicing_user = new_test_user(
            self.env,
            login="forecast_invoicing_user",
            groups="account.group_account_invoice",
        )

        forecast = self._forecast_lines(invoice, env=self.env(user=invoicing_user))

        self.assertEqual(len(forecast), 1)

    def test_internal_user_without_accounting_cannot_read_forecast(self):
        internal_user = new_test_user(
            self.env, login="forecast_internal_user", groups="base.group_user"
        )

        with self.assertRaises(AccessError):
            self.env(user=internal_user)["receivable.forecast"].search([])

    def test_multi_company_rule(self):
        company_1 = self.env.company
        company_2_data = self.setup_other_company()
        company_2 = company_2_data["company"]
        invoice_1 = self._create_invoice_one_line(price_unit=100.0, post=True)
        invoice_2 = self._create_invoice_one_line(
            price_unit=200.0,
            company_id=company_2.id,
            journal_id=company_2_data["default_journal_sale"].id,
            post=True,
        )
        invoices = invoice_1 + invoice_2

        only_company_1 = self._forecast_lines(
            invoices, env=self.env(context={"allowed_company_ids": company_1.ids})
        )
        both_companies = self._forecast_lines(
            invoices,
            env=self.env(context={"allowed_company_ids": (company_1 + company_2).ids}),
        )

        self.assertEqual(only_company_1.move_id, invoice_1)
        self.assertEqual(both_companies.move_id, invoices)
