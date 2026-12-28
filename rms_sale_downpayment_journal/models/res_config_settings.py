# Copyright 2026 Xtendoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    downpayment_journal_id = fields.Many2one(
        related="company_id.downpayment_journal_id",
        readonly=False,
    )
