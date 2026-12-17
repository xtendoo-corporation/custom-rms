from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_limit_discontinued_stock = fields.Boolean(
        string='Descontinuados: presupuestar solo hasta el stock disponible',
        config_parameter='rms_product_state.limit_discontinued_stock',
    )
