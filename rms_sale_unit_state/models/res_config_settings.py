from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_custom_discounts = fields.Boolean(
        string='Usar descuentos propios para 2ª Mano y Ex-Demo',
        config_parameter='rms_sale_unit_state.custom_discounts',
        default=False,
    )
    rms_second_hand_discount = fields.Float(
        string='Descuento de 2ª Mano (%)',
        config_parameter='rms_sale_unit_state.second_hand_discount',
        default=10.0,
    )
    rms_ex_demo_discount = fields.Float(
        string='Descuento de Ex-Demo (%)',
        config_parameter='rms_sale_unit_state.ex_demo_discount',
        default=0.0,
    )

    @api.constrains('rms_second_hand_discount', 'rms_ex_demo_discount')
    def _check_unit_state_discounts(self):
        for settings in self:
            if not (0.0 <= settings.rms_second_hand_discount <= 100.0 and
                    0.0 <= settings.rms_ex_demo_discount <= 100.0):
                raise ValidationError('Los descuentos deben estar entre 0 y 100 %.')

    def set_values(self):
        self._check_unit_state_discounts()
        result = super().set_values()
        # Conserva el cero explícito: es distinto del valor predeterminado 10.
        params = self.env['ir.config_parameter'].sudo()
        params.set_param('rms_sale_unit_state.second_hand_discount', str(self.rms_second_hand_discount))
        params.set_param('rms_sale_unit_state.ex_demo_discount', str(self.rms_ex_demo_discount))
        return result
