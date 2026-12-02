from odoo.tools.misc import str2bool

PARAM_PREFIX = 'rms_sale_unit_state.'


def _rms_feature_enabled(env, key):
    raw = env['ir.config_parameter'].sudo().get_param(PARAM_PREFIX + key, 'False')
    try:
        return str2bool(raw, default=False)
    except (ValueError, TypeError, AttributeError):
        return False
