from . import models


def uninstall_hook(env):
    env['ir.config_parameter'].search([('key', '=', 'rms_unit_state_board.add_to_quote')]).unlink()
