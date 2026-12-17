def migrate(cr, version):
    """Precio neto por serie: se quita el descuento por estado (2ª Mano / Ex-Demo).

    Se eliminan el campo huérfano ``product.state.default_discount`` (columna y metadatos) y los
    parámetros de sistema de las capas antiguas, por si siguen en la BD. Las líneas de presupuesto
    ya existentes conservan su descuento (no se recalculan)."""
    cr.execute("""
        DELETE FROM ir_model_data WHERE model = 'ir.model.fields'
        AND res_id IN (SELECT f.id FROM ir_model_fields f
                       WHERE f.model = 'product.state' AND f.name = 'default_discount')""")
    cr.execute("DELETE FROM ir_model_fields WHERE model = 'product.state' AND name = 'default_discount'")
    cr.execute("ALTER TABLE product_state DROP COLUMN IF EXISTS default_discount")
    cr.execute(
        "DELETE FROM ir_config_parameter WHERE key LIKE 'rms_sale_unit_state.%' "
        "OR key LIKE 'rms_unit_state_board.%' OR key LIKE 'rms_product_state.%discount%'")

    # 2ª Mano solo en paquete: activo por defecto (se puede desactivar en Ajustes → Ventas).
    cr.execute("""
        INSERT INTO ir_config_parameter (key, value, create_date, write_date)
        VALUES ('rms_product_state.second_hand_only_in_pack', 'True', now(), now())
        ON CONFLICT (key) DO NOTHING""")
