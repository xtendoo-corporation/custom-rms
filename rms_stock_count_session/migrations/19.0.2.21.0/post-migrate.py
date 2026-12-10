"""El producto que un operario tenía elegido antes de esta versión pasa a
valer para una sola lectura: no se sabe si lo leyó o lo eligió a mano, y
dejarlo pegado es justo lo que esta versión evita."""


def migrate(cr, version):
    cr.execute("""
        UPDATE rms_stock_count_operator
           SET product_one_use = TRUE
         WHERE current_product_id IS NOT NULL AND product_explicit
           AND NOT COALESCE(product_pinned, FALSE)
    """)
