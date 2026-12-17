def migrate(cr, version):
    """Capa rms_sale_unit_state / rms_unit_state_board retirada: sus interruptores ya no tienen efecto.

    (Los módulos deben desinstalarse ANTES de desplegar.) El descuento por estado que se llegó a
    introducir en esta versión se eliminó después (ver 19.0.1.3.0: precio neto por serie)."""
    cr.execute(
        "DELETE FROM ir_config_parameter WHERE key LIKE 'rms_sale_unit_state.%' "
        "OR key = 'rms_unit_state_board.add_to_quote'")
