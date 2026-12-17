from odoo import api, fields, models

from .feature_flags import PARAM_PREFIX
from .feature_flags import _rms_feature_enabled


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_sell_discontinued = fields.Boolean(string='Vender cajas nuevas de descontinuados')

    def get_values(self):
        result = super().get_values()
        params = self.env['ir.config_parameter'].sudo()
        result.update(rms_sell_discontinued=_rms_feature_enabled(self.env, 'sell_discontinued'))
        return result

    def set_values(self):
        self.ensure_one()
        current = self.get_values()
        result = super().set_values()
        params = self.env['ir.config_parameter']
        for field, key in (
            ('rms_sell_discontinued', 'sell_discontinued'),
        ):
            if self[field] != current[field]:
                params.set_param(PARAM_PREFIX + key, str(self[field]))
        return result
