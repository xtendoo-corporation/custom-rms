# Copyright 2026 Xtendoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    downpayment_journal_id = fields.Many2one(
        comodel_name="account.journal",
        string="Down Payment Journal",
        domain="[('type', '=', 'sale'), ('company_id', '=', id)]",
        help="Sales journal used for the down payment invoices created from "
        "sales orders of this company.",
    )

    @api.constrains("downpayment_journal_id")
    def _check_downpayment_journal_id(self):
        for company in self.filtered("downpayment_journal_id"):
            journal = company.downpayment_journal_id
            if journal.type != "sale" or journal.company_id != company:
                raise ValidationError(
                    _(
                        "The down payment journal of %(company)s must be a sales "
                        "journal of that same company.",
                        company=company.display_name,
                    )
                )
