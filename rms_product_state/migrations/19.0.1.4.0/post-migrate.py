def migrate(cr, version):
    """Límite de stock de los descontinuados: activo por defecto (se puede desactivar en Ajustes → Ventas)."""
    cr.execute("""
        INSERT INTO ir_config_parameter (key, value, create_date, write_date)
        VALUES ('rms_product_state.limit_discontinued_stock', 'True', now(), now())
        ON CONFLICT (key) DO NOTHING""")
