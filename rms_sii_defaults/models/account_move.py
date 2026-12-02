from odoo import api, models

SII_DESCRIPTION_IN = "Adquisición de bienes y servicios"
SII_DESCRIPTION_IN_DUA = "Importación de mercancías (DUA)"
SII_DESCRIPTION_OUT = "Venta de equipos y servicios audiovisuales"


class AccountMove(models.Model):
    _inherit = "account.move"

    def _rms_sii_default_description(self):
        """Texto por defecto de DescripcionOperacion según el tipo de factura."""
        self.ensure_one()
        if self.move_type in ("out_invoice", "out_refund"):
            return SII_DESCRIPTION_OUT
        if self.move_type in ("in_invoice", "in_refund"):
            if self.sii_dua_invoice:
                return SII_DESCRIPTION_IN_DUA
            return SII_DESCRIPTION_IN
        return False

    @api.depends("sii_dua_invoice")
    def _compute_sii_description(self):
        """Si tras el cálculo estándar la descripción está vacía o es '/',
        se pone un texto fijo (editable a mano en la factura)."""
        super()._compute_sii_description()
        for invoice in self:
            if (invoice.sii_description or "/").strip() in ("", "/"):
                text = invoice._rms_sii_default_description()
                if text:
                    invoice.sii_description = text

    def _get_account_registration_date(self):
        """En los DUA la fecha de registro contable es la de admisión del
        DUA (fecha de la factura/asiento), no la de envío. El resto de
        facturas siguen el comportamiento estándar."""
        self.ensure_one()
        if (
            not self.sii_account_registration_date
            and self.move_type in ("in_invoice", "in_refund")
            and self.sii_dua_invoice
        ):
            return self.invoice_date or self.date
        return super()._get_account_registration_date()
