from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AccountAccount(models.Model):
    _inherit = "account.account"

    receivable_forecast_bridge = fields.Boolean(
        string="Cuenta puente de compensación",
        help="Las partidas abiertas de esta cuenta aparecen en la Previsión de "
        "cobros como compensaciones pendientes. Debe permitir conciliación.",
    )

    @api.constrains("receivable_forecast_bridge", "reconcile")
    def _check_receivable_forecast_bridge(self):
        for account in self:
            if account.receivable_forecast_bridge and not account.reconcile:
                raise ValidationError(
                    _(
                        "La cuenta puente %s debe permitir conciliación para "
                        "poder saber qué partidas siguen abiertas.",
                        account.display_name,
                    )
                )
