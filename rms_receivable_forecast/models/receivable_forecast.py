from odoo import fields, models, tools
from odoo.tools import SQL

FORECAST_TYPES = [
    ("invoice", "Factura pendiente de cobro"),
    ("advance", "Anticipo sin factura"),
    ("refund", "Abono pendiente"),
    ("compensation", "Compensación en cuenta puente"),
    ("other", "Apertura / asiento manual"),
]


class ReceivableForecast(models.Model):
    """Vista SQL de solo lectura con las partidas abiertas de clientes.

    Cada línea es un apunte contable sin conciliar en una cuenta a cobrar
    (430...) o en una cuenta marcada como puente de compensación. El tipo se
    deduce del documento de origen: factura, abono, cobro bancario o asiento.
    """

    _name = "receivable.forecast"
    _description = "Previsión de cobros"
    _auto = False
    _order = "date_maturity, id"
    _rec_name = "move_name"

    move_line_id = fields.Many2one("account.move.line", string="Apunte", readonly=True)
    move_id = fields.Many2one("account.move", string="Asiento", readonly=True)
    move_name = fields.Char(string="Número", readonly=True)
    name = fields.Char(string="Etiqueta", readonly=True)
    ref = fields.Char(string="Referencia", readonly=True)
    date = fields.Date(string="Fecha", readonly=True)
    date_maturity = fields.Date(string="Vencimiento", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Cliente", readonly=True)
    company_id = fields.Many2one("res.company", string="Empresa", readonly=True)
    account_id = fields.Many2one("account.account", string="Cuenta", readonly=True)
    journal_id = fields.Many2one("account.journal", string="Diario", readonly=True)
    currency_id = fields.Many2one("res.currency", string="Moneda", readonly=True)
    forecast_type = fields.Selection(FORECAST_TYPES, string="Tipo", readonly=True)
    amount_original = fields.Monetary(string="Importe original", readonly=True)
    amount_residual = fields.Monetary(
        string="Pendiente",
        readonly=True,
        help="Positivo: nos deben. Negativo: el cliente tiene saldo a su favor.",
    )
    is_overdue = fields.Boolean(string="Vencido", readonly=True)
    days_overdue = fields.Integer(string="Días vencido", readonly=True)

    def _query(self):
        return SQL(
            """
            SELECT
                aml.id AS id,
                aml.id AS move_line_id,
                aml.move_id AS move_id,
                aml.move_name AS move_name,
                aml.name AS name,
                aml.ref AS ref,
                aml.date AS date,
                COALESCE(aml.date_maturity, aml.date) AS date_maturity,
                aml.partner_id AS partner_id,
                aml.company_id AS company_id,
                aml.account_id AS account_id,
                aml.journal_id AS journal_id,
                aml.company_currency_id AS currency_id,
                aml.balance AS amount_original,
                aml.amount_residual AS amount_residual,
                CASE
                    WHEN acc.receivable_forecast_bridge THEN 'compensation'
                    WHEN am.move_type IN ('out_invoice', 'out_receipt') THEN 'invoice'
                    WHEN am.move_type = 'out_refund' THEN 'refund'
                    WHEN aj.type IN ('bank', 'cash')
                         AND aml.amount_residual < 0 THEN 'advance'
                    ELSE 'other'
                END AS forecast_type,
                (aml.amount_residual > 0
                 AND COALESCE(aml.date_maturity, aml.date) < CURRENT_DATE
                ) AS is_overdue,
                CASE
                    WHEN aml.amount_residual > 0
                         AND COALESCE(aml.date_maturity, aml.date) < CURRENT_DATE
                    THEN CURRENT_DATE - COALESCE(aml.date_maturity, aml.date)
                    ELSE 0
                END AS days_overdue
            FROM account_move_line aml
            JOIN account_move am ON am.id = aml.move_id
            JOIN account_account acc ON acc.id = aml.account_id
            JOIN account_journal aj ON aj.id = aml.journal_id
            WHERE am.state = 'posted'
              AND aml.reconciled IS NOT TRUE
              AND aml.amount_residual <> 0
              AND (acc.account_type = 'asset_receivable'
                   OR acc.receivable_forecast_bridge IS TRUE)
            """
        )

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            SQL(
                "CREATE OR REPLACE VIEW %s AS (%s)",
                SQL.identifier(self._table),
                self._query(),
            )
        )

    def action_open_move(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "res_id": self.move_id.id,
            "view_mode": "form",
            "target": "current",
        }
