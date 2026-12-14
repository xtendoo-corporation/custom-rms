from odoo import api, fields, models

SII_DESCRIPTION_IN = "Adquisición de bienes y servicios"
SII_DESCRIPTION_IN_DUA = "Importación de mercancías (DUA)"
SII_DESCRIPTION_OUT = "Venta de equipos y servicios audiovisuales"
SII_DESCRIPTION_PREFIX = "S/FRA "
SII_DESCRIPTION_SIZE = 500
# NIF de la AEAT: es el «proveedor» de las facturas DUA contabilizadas a su
# nombre; el exportador solo se conoce si hay una factura con el MRN anotado.
AEAT_VAT = "Q2826000H"


def _normalize_mrn(value):
    """MRN comparable: sin espacios y en mayúsculas."""
    return "".join((value or "").split()).upper()


class AccountMove(models.Model):
    _inherit = "account.move"

    rms_dua_mrn = fields.Char(
        string="MRN/DUA asociado",
        copy=False,
        index="btree_not_null",
        help="MRN del DUA con el que se despachó la mercancía de esta factura "
        "del exportador. Permite que la descripción SII del DUA sea «S/FRA "
        "<MRN> <proveedor original>» sin teclearla.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("rms_dua_mrn"):
                vals["rms_dua_mrn"] = _normalize_mrn(vals["rms_dua_mrn"])
        moves = super().create(vals_list)
        moves._rms_refresh_dua_descriptions(moves.mapped("rms_dua_mrn"))
        return moves

    def write(self, vals):
        if "rms_dua_mrn" not in vals:
            return super().write(vals)
        vals = dict(vals, rms_dua_mrn=_normalize_mrn(vals["rms_dua_mrn"]) or False)
        mrns = self.mapped("rms_dua_mrn")
        res = super().write(vals)
        self._rms_refresh_dua_descriptions(mrns + [vals["rms_dua_mrn"]])
        return res

    def _rms_refresh_dua_descriptions(self, mrns):
        """Al anotar o cambiar el MRN de un exportador, recalcula la descripción
        de los DUA en borrador con ese MRN como referencia."""
        duas = self.browse()
        for mrn in {m for m in mrns if m}:
            duas |= (
                self.sudo()
                .search(
                    [
                        ("move_type", "in", ("in_invoice", "in_refund")),
                        ("state", "=", "draft"),
                        ("ref", "ilike", mrn),
                    ]
                )
                .filtered(lambda m, mrn=mrn: _normalize_mrn(m.ref) == mrn)
            )
        if duas:
            self.env.add_to_compute(self._fields["sii_description"], duas)

    def _rms_dua_original_supplier(self):
        """Nombre del proveedor original (exportador) de un DUA: el de la
        factura de la misma compañía que tiene anotado este MRN. False si no
        hay ninguna o si hay varias con proveedores distintos (no se inventa)."""
        self.ensure_one()
        mrn = _normalize_mrn(self.ref)
        if not mrn:
            return False
        domain = [
            ("rms_dua_mrn", "=", mrn),
            ("move_type", "=", "in_invoice"),
            ("state", "!=", "cancel"),
            ("company_id", "=", self.company_id.id),
        ]
        if self._origin.id:
            domain.append(("id", "!=", self._origin.id))
        partners = self.sudo().search(domain).commercial_partner_id
        if len(partners) != 1:
            return False
        return " ".join((partners.name or "").split()) or False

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
        proveedor> <proveedor>». En un DUA el nº es el MRN (campo referencia) y
        el proveedor es el exportador de la factura que lo tiene anotado
        («MRN/DUA asociado»), si hay una sola; si no, el de la factura.
        Devuelve False si falta la referencia o el proveedor, o si el proveedor
        es la AEAT (DUA a su nombre): no se inventa."""
        self.ensure_one()
        number = " ".join((self.ref or "").split())
        original = self.sii_dua_invoice and self._rms_dua_original_supplier()
        if original:
            # DUA con exportador asociado por MRN: «S/FRA <MRN> <exportador>»
            return f"{SII_DESCRIPTION_PREFIX}{number} {original}"[
                :SII_DESCRIPTION_SIZE
            ]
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
