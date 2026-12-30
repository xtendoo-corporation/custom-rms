# -*- coding: utf-8 -*-

from odoo import fields, models
from odoo.exceptions import AccessError, ValidationError

from ..models.restrictions import PRICELIST_ERROR, cannot_create_contacts


class PartnerPricelistChange(models.TransientModel):
    """Cambio del tipo de cliente (tarifa) de un cliente ya dado de alta: solo
    Administración, por causa justificada y dejando anotado el motivo."""
    _name = 'rms.partner.pricelist.change'
    _description = 'Cambiar tipo de cliente'

    partner_id = fields.Many2one('res.partner', string='Cliente', required=True, readonly=True)
    current_pricelist_id = fields.Many2one(related='partner_id.property_product_pricelist',
                                           string='Tipo de cliente actual')
    pricelist_id = fields.Many2one('product.pricelist', string='Nuevo tipo de cliente', required=True)
    reason = fields.Text(string='Motivo', required=True)

    def action_apply(self):
        self.ensure_one()
        if cannot_create_contacts(self.env):
            raise AccessError(PRICELIST_ERROR)
        reason = (self.reason or '').strip()
        if not reason:
            raise ValidationError('Indica el motivo del cambio.')
        if self.pricelist_id == self.partner_id.property_product_pricelist:
            raise ValidationError('El cliente ya tiene ese tipo de cliente.')
        self.partner_id.with_context(rms_pricelist_change_reason=reason).write(
            {'property_product_pricelist': self.pricelist_id.id}
        )
        return {'type': 'ir.actions.act_window_close'}
