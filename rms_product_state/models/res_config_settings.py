from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_limit_discontinued_stock = fields.Boolean(
        string='Descontinuados: presupuestar solo hasta el stock disponible',
        config_parameter='rms_product_state.limit_discontinued_stock',
    )
    rms_second_hand_only_in_pack = fields.Boolean(
        string='2ª Mano solo en paquete',
        config_parameter='rms_product_state.second_hand_only_in_pack',
    )
