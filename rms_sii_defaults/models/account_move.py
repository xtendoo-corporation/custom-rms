from odoo import api, models

SII_DESCRIPTION_IN = "Adquisición de bienes y servicios"
SII_DESCRIPTION_IN_DUA = "Importación de mercancías (DUA)"
SII_DESCRIPTION_OUT = "Venta de equipos y servicios audiovisuales"
SII_DESCRIPTION_PREFIX = "S/FRA "
SII_DESCRIPTION_SIZE = 500
# NIF de la AEAT: es el «proveedor» de las facturas DUA contabilizadas a su
# nombre; el exportador real no es un dato de la factura, no se inventa.
AEAT_VAT = "Q2826000H"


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

    def _rms_sii_supplier_description(self):
        """Formato Sage de las facturas recibidas: «S/FRA <nº factura del
        proveedor> <proveedor>». En un DUA el nº es el MRN (campo referencia).
        Devuelve False si falta la referencia o el proveedor, o si el proveedor
        es la AEAT (DUA a su nombre): no se inventa."""
        self.ensure_one()
        number = " ".join((self.ref or "").split())
        partner = " ".join((self.commercial_partner_id.name or "").split())
        vat = (self.commercial_partner_id.vat or "").replace(" ", "").upper()
        if not number or not partner or vat.endswith(AEAT_VAT):
            return False
        text = f"{SII_DESCRIPTION_PREFIX}{number} {partner}"
        return text[:SII_DESCRIPTION_SIZE]

    def _rms_sii_description_is_auto(self):
        """True si la descripción actual no la escribió el usuario: vacía, '/',
        un texto genérico nuestro o ya generada con el formato «S/FRA ...»."""
        self.ensure_one()
        current = (self.sii_description or "").strip()
        return (
            current in ("", "/", SII_DESCRIPTION_IN, SII_DESCRIPTION_IN_DUA)
            or current == SII_DESCRIPTION_OUT
            or current.startswith(SII_DESCRIPTION_PREFIX)
        )

    @api.depends("sii_dua_invoice", "ref", "partner_id", "commercial_partner_id.name")
    def _compute_sii_description(self):
        """Facturas recibidas: «S/FRA <nº> <proveedor>» solo en borrador (nunca
        se reescribe una factura contabilizada o enviada) y mientras la
        descripción no sea manual; si falta referencia o proveedor, texto
        genérico. Resto de facturas: texto fijo si la
        descripción está vacía o es '/'. Siempre editable a mano."""
        super()._compute_sii_description()
        for invoice in self:
            if invoice.move_type in ("in_invoice", "in_refund"):
                if invoice.state != "draft" or invoice.aeat_state not in (
                    "not_sent",
                    False,
                ):
                    continue
                if not invoice._rms_sii_description_is_auto():
                    continue
                text = (
                    invoice._rms_sii_supplier_description()
                    or invoice._rms_sii_default_description()
                )
                if text:
                    invoice.sii_description = text
            elif (invoice.sii_description or "/").strip() in ("", "/"):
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
