# Copyright 2026 Xtendoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import _, models
from odoo.exceptions import UserError


class SaleAdvancePaymentInv(models.TransientModel):
    _inherit = "sale.advance.payment.inv"

    def _prepare_down_payment_invoice_values(self, order, so_lines):
        values = super()._prepare_down_payment_invoice_values(order, so_lines)
        journal = order.company_id.downpayment_journal_id
        if not journal:
            raise UserError(
                _(
                    "No down payment journal is configured for %(company)s. "
                    "Set it in Sales > Configuration > Settings > Invoicing > "
                    "Down Payment Journal.",
                    company=order.company_id.display_name,
                )
            )
        values["journal_id"] = journal.id
        return values
