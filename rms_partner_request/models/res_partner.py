# -*- coding: utf-8 -*-

from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    rms_strict_ficha = fields.Boolean(
        string='Ficha completa obligatoria', copy=False,
        help='Cliente dado de alta con una solicitud: no se confirma ningún pedido suyo hasta que '
             'la ficha esté completa, salvo que Administración lo autorice. A los demás clientes '
             'solo se les avisa.')
    rms_reception_hours = fields.Char(string='Horario de recepción')
    rms_ficha_reminder_date = fields.Date(
        string='Último aviso para completar la ficha', copy=False, readonly=True,
        help='Fecha del último pedido en que se pidió al comercial completar la ficha del cliente. '
             'No se vuelve a pedir hasta pasados %s días.' % 90)

    def _rms_ficha_missing(self, shipping=None, invoice=None):
        """Datos que faltan en la ficha del cliente para confirmar un pedido
        (acordado con Dirección y Administración, 30-31/12/2026). `shipping` e
        `invoice` son las direcciones de entrega y de facturación del pedido."""
        self.ensure_one()
        partner = self.sudo().commercial_partner_id
        shipping = (shipping or partner).sudo()
        invoice = (invoice or partner).sudo()
        missing = []
        if not partner.vat:
            missing.append('CIF/NIF')
        address = ['street', 'zip', 'city', 'country_id']
        if partner.country_id.code == 'ES':
            address.append('state_id')
        if not all(partner[name] for name in address):
            missing.append('Dirección fiscal completa')
        if not all(shipping[name] for name in ('street', 'zip', 'city', 'country_id')):
            missing.append('Dirección de entrega completa')
        if not (shipping.phone or getattr(shipping, 'mobile', False)):
            missing.append('Teléfono de contacto de la entrega')
        if not (shipping.rms_reception_hours or partner.rms_reception_hours):
            missing.append('Horario de recepción')
        if not invoice.email:
            missing.append('Correo de facturación')
        if not (invoice.phone or partner.phone or partner.child_ids.filtered(
                lambda child: child.type == 'contact' and child.phone and child.function
                and 'pago' in child.function.lower())):
            missing.append('Teléfono de facturación y pagos')
        if 'property_payment_term_id' in partner._fields and not partner.property_payment_term_id:
            missing.append('Forma de pago')
        # Domiciliación (modo de pago que exige mandato SEPA): IBAN y mandato.
        mode = partner['customer_payment_mode_id'] if 'customer_payment_mode_id' in partner._fields else False
        if mode and getattr(mode.payment_method_id, 'mandate_required', False):
            if not partner.bank_ids:
                missing.append('IBAN')
            if 'valid_mandate_id' in partner._fields and not partner.valid_mandate_id:
                missing.append('Mandato SEPA firmado')
        # Clientes de la UE: NIF-IVA validado en VIES (si la compañía lo comprueba).
        europe = self.env.ref('base.europe', raise_if_not_found=False)
        company = self.env.company
        if (europe and partner.country_id in europe.country_ids and partner.country_id.code != 'ES'
                and 'vies_valid' in partner._fields and getattr(company, 'vat_check_vies', False)
                and not partner.vies_valid):
            missing.append('NIF-IVA validado en VIES')
        # Administraciones públicas (FACe): códigos DIR3.
        if partner._fields.get('facturae') and partner.facturae and not all(
                partner[name] for name in ('oficina_contable', 'organo_gestor', 'unidad_tramitadora')):
            missing.append('Códigos DIR3')
        return missing
