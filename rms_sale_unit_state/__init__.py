from . import models


def uninstall_hook(env):
    keys = [
        'rms_sale_unit_state.custom_discounts',
        'rms_sale_unit_state.second_hand_discount',
        'rms_sale_unit_state.ex_demo_discount',
        'rms_sale_unit_state.sell_discontinued',
        'rms_sale_unit_state.discontinued_discount',
        'rms_sale_unit_state.only_in_stock',
        'rms_sale_unit_state.safe_archive',
    ]
    env['ir.config_parameter'].sudo().search([('key', 'in', keys)]).unlink()
