from . import models


def uninstall_hook(env):
    params = env['ir.config_parameter'].search([
        ('key', '=like', 'rms_sale_unit_state.%'),
    ])
    params.filtered(lambda param: param.key.startswith('rms_sale_unit_state.')).unlink()
