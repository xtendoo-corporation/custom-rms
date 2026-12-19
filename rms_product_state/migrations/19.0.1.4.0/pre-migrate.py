"""Descontinuado ya no cambia la categoría del producto.

Devuelve a su categoría anterior los productos que la versión 19.0.1.3.0 movió a «Descatalogado / {MARCA}»
(los que tienen ``rms_prev_categ_id``). Va en pre-migrate porque la columna deja de existir en el modelo.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 'product_template' AND column_name = 'rms_prev_categ_id'
    """)
    if not cr.fetchone():
        return
    cr.execute("""
        UPDATE product_template pt
           SET categ_id = pt.rms_prev_categ_id
          FROM product_category prev
         WHERE prev.id = pt.rms_prev_categ_id
           AND pt.rms_prev_categ_id IS NOT NULL
        RETURNING pt.id
    """)
    restored = [row[0] for row in cr.fetchall()]
    cr.execute("UPDATE product_template SET rms_prev_categ_id = NULL WHERE rms_prev_categ_id IS NOT NULL")
    _logger.info('rms_product_state: %s productos devueltos a su categoría anterior: %s', len(restored), restored)
