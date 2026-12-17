from odoo import api, fields, models

from .feature_flags import PARAM_PREFIX
from .feature_flags import _rms_feature_enabled


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_sell_discontinued = fields.Boolean(string='Vender cajas nuevas de descontinuados')
    rms_only_in_stock = fields.Boolean(string='Ofrecer solo cajas en inventario')
    rms_salesperson_boxes = fields.Boolean(string='Los comerciales pueden elegir cajas sin permiso de inventario')
    rms_safe_archive = fields.Boolean(string='Archivado seguro de descontinuados')

    def get_values(self):
        result = super().get_values()
        params = self.env['ir.config_parameter'].sudo()
        result.update(rms_sell_discontinued=_rms_feature_enabled(self.env, 'sell_discontinued'),
                      rms_only_in_stock=_rms_feature_enabled(self.env, 'only_in_stock'),
                      rms_safe_archive=_rms_feature_enabled(self.env, 'safe_archive'),
                      rms_salesperson_boxes=_rms_feature_enabled(self.env, 'salesperson_boxes'))
        return result

    def set_values(self):
        self.ensure_one()
        current = self.get_values()
        result = super().set_values()
        params = self.env['ir.config_parameter']
        for field, key in (
            ('rms_sell_discontinued', 'sell_discontinued'),
            ('rms_only_in_stock', 'only_in_stock'),
            ('rms_safe_archive', 'safe_archive'),
            ('rms_salesperson_boxes', 'salesperson_boxes'),
        ):
            if self[field] != current[field]:
                params.set_param(PARAM_PREFIX + key, str(self[field]))
        return result
