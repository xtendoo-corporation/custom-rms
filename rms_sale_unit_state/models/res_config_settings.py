from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import str2bool

from .sale_order_line import PARAM_PREFIX, _rms_unit_state_percentages
from .feature_flags import _rms_feature_enabled


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_custom_discounts = fields.Boolean(
        string='Usar descuentos propios para 2ª Mano y Ex-Demo', default=False,
    )
    rms_second_hand_discount = fields.Float(string='Descuento de 2ª Mano (%)', default=10.0)
    rms_ex_demo_discount = fields.Float(string='Descuento de Ex-Demo (%)', default=0.0)

    rms_sell_discontinued = fields.Boolean(string='Vender cajas nuevas de descontinuados')
    rms_only_in_stock = fields.Boolean(string='Ofrecer solo cajas en inventario')
    rms_salesperson_boxes = fields.Boolean(string='Los comerciales pueden elegir cajas sin permiso de inventario')
    rms_safe_archive = fields.Boolean(string='Archivado seguro de descontinuados')
    rms_discontinued_discount = fields.Float(string='Descuento de descontinuados (%)', default=0.0)

    @api.constrains('rms_second_hand_discount', 'rms_ex_demo_discount', 'rms_discontinued_discount')
    def _check_unit_state_discounts(self):
        for settings in self:
            if not (0.0 <= settings.rms_second_hand_discount <= 100.0 and
                    0.0 <= settings.rms_ex_demo_discount <= 100.0 and
                    0.0 <= settings.rms_discontinued_discount <= 100.0):
                raise ValidationError('Los descuentos deben estar entre 0 y 100 %.')

    def get_values(self):
        result = super().get_values()
        params = self.env['ir.config_parameter'].sudo()
        try:
            active = str2bool(params.get_param(PARAM_PREFIX + 'custom_discounts', 'False'), default=False)
        except (ValueError, TypeError, AttributeError):
            active = False
        discounts = _rms_unit_state_percentages(params)
        result.update(rms_custom_discounts=active,
                      rms_second_hand_discount=discounts['second_hand'],
                      rms_ex_demo_discount=discounts['ex_demo'],
                      rms_discontinued_discount=discounts['discontinued'],
                      rms_sell_discontinued=_rms_feature_enabled(self.env, 'sell_discontinued'),
                      rms_only_in_stock=_rms_feature_enabled(self.env, 'only_in_stock'),
                      rms_safe_archive=_rms_feature_enabled(self.env, 'safe_archive'),
                      rms_salesperson_boxes=_rms_feature_enabled(self.env, 'salesperson_boxes'))
        return result

    def set_values(self):
        self.ensure_one()
        self._check_unit_state_discounts()
        current = self.get_values()
        result = super().set_values()
        params = self.env['ir.config_parameter']
        for field, key in (
            ('rms_custom_discounts', 'custom_discounts'),
            ('rms_sell_discontinued', 'sell_discontinued'),
            ('rms_only_in_stock', 'only_in_stock'),
            ('rms_safe_archive', 'safe_archive'),
            ('rms_salesperson_boxes', 'salesperson_boxes'),
            ('rms_discontinued_discount', 'discontinued_discount'),
            ('rms_second_hand_discount', 'second_hand_discount'),
            ('rms_ex_demo_discount', 'ex_demo_discount'),
        ):
            if self[field] != current[field]:
                params.set_param(PARAM_PREFIX + key, str(self[field]))
        return result
