from odoo import api, fields, models

RMS_SII_STATUS = [
    ("na", "No aplica"),
    ("not_sent", "No enviada"),
    ("queued", "En cola de envío"),
    ("error", "Error de envío"),
    ("sent", "Enviada"),
    ("sent_w_errors", "Aceptada con errores"),
    ("modified", "Enviada, con cambios pendientes"),
    ("cancelled", "Anulada en el SII"),
]
# Estados «pendiente de acción»: lo que el listado de no enviadas debe mostrar
RMS_SII_PENDING = ["not_sent", "queued", "error", "modified"]
SCHEDULE_BATCH = 500


class AccountMove(models.Model):
    _inherit = "account.move"

    rms_sii_status = fields.Selection(
        selection=RMS_SII_STATUS,
        string="Estado SII",
        compute="_compute_rms_sii_status",
        store=True,
        index=True,
    )
    rms_sii_sent_date = fields.Datetime(
        string="Fecha de envío al SII",
        readonly=True,
        copy=False,
        help="Última vez que la AEAT contestó a un envío de esta factura.",
    )

    @api.depends(
        "state",
        "move_type",
        "aeat_state",
        "aeat_send_failed",
        "sii_send_date",
        "company_id.sii_enabled",
        "company_id.sii_start_date",
        "journal_id.sii_enabled",
        "fiscal_position_id.aeat_active",
        "date",
    )
    def _compute_rms_sii_status(self):
        for move in self:
            move.rms_sii_status = move._rms_sii_status()

    def _rms_sii_status(self):
        self.ensure_one()
        if not self.is_invoice():
            return "na"
        state = self.aeat_state or "not_sent"
        if state in ("cancelled", "cancelled_modified"):
            return "cancelled"
        if state == "sent_modified":
            return "modified"
        if state == "sent_w_errors":
            return "sent_w_errors"
        if state == "sent":
            return "sent"
        # not_sent
        if self.state != "posted" or not self.sii_enabled:
            return "na"
        if self.aeat_send_failed:
            return "error"
        if self.sii_send_date:
            return "queued"
        return "not_sent"

    def _get_sii_response_line_vals(self, line, csv):
        vals = super()._get_sii_response_line_vals(line, csv)
        if "aeat_state" in vals or vals.get("aeat_send_failed"):
            vals["rms_sii_sent_date"] = fields.Datetime.now()
        return vals

    @api.model
    def _rms_sii_schedule_pending_domain(self):
        return [
            ("state", "=", "posted"),
            ("aeat_state", "=", "not_sent"),
            ("aeat_send_failed", "=", False),
            ("sii_send_date", "=", False),
            ("move_type", "in", self.get_sale_types() + self.get_purchase_types()),
            ("company_id.sii_enabled", "=", True),
            ("company_id.sii_method", "=", "auto"),
            ("sii_enabled", "in", [True]),
        ]

    @api.model
    def _cron_rms_sii_schedule_pending(self):
        """Programa el envío de las facturas pendientes (ventas, compras y DUA a
        la vez) de las compañías en método automático. No reintenta las que ya
        fallaron: esas se revisan a mano (filtro «SII: error»)."""
        moves = self.search(
            self._rms_sii_schedule_pending_domain(),
            order="date, id",
            limit=SCHEDULE_BATCH,
        )
        moves._process_sii_send()
        return len(moves)
