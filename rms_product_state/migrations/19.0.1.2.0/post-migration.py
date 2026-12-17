from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Descuento por estado: una sola fuente (``product.state.default_discount``).

    Antes: 10 % fijo en código para 2ª Mano y, apagado, un parámetro
    ``rms_sale_unit_state.*_discount`` (flag ``custom_discounts``). Si el flag
    estaba activo se respetan sus porcentajes; si no, 10 % para 2ª Mano y
    Ex-Demo (Ex-Demo pendiente de confirmar por Álvaro).
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    params = env['ir.config_parameter'].sudo()
    custom = (params.get_param('rms_sale_unit_state.custom_discounts') or '').lower() in ('1', 'true')
    for code in ('second_hand', 'ex_demo'):
        state = env['product.state'].with_context(active_test=False).search([('code', '=', code)], limit=1)
        if not state or state.default_discount:
            continue
        value = 10.0
        if custom:
            raw = params.get_param('rms_sale_unit_state.%s_discount' % code)
            try:
                value = float(str(raw).replace(',', '.'))
            except (TypeError, ValueError):
                pass
        if 0.0 <= value <= 100.0:
            state.default_discount = value

    # Capa rms_sale_unit_state / rms_unit_state_board retirada: sus interruptores
    # ya no tienen efecto. (Los módulos deben desinstalarse ANTES de desplegar.)
    cr.execute(
        "DELETE FROM ir_config_parameter WHERE key LIKE 'rms_sale_unit_state.%' "
        "OR key = 'rms_unit_state_board.add_to_quote'")
