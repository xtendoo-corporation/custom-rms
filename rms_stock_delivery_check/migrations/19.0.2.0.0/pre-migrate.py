import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """La ficha por unidad (rms.deposit.unit) desaparece: salidas y vueltas se leen de los albaranes hechos y
    lo que hay en casa del cliente, del stock real. Se corta si hubiera fichas que NO se pueden reconstruir
    desde un albarán de salida hecho (no debería: solo nacen al validar uno)."""
    cr.execute("SELECT to_regclass('rms_deposit_unit')")
    if not cr.fetchone()[0]:
        return
    cr.execute("""
        SELECT count(*), count(*) FILTER (WHERE u.state = 'out'),
               count(*) FILTER (WHERE p.id IS NULL OR p.state != 'done')
          FROM rms_deposit_unit u LEFT JOIN stock_picking p ON p.id = u.out_picking_id""")
    total, fuera, huerfanas = cr.fetchone()
    _logger.info("rms_deposit_unit: %s fichas (%s fuera) pasan a leerse de albaranes y stock", total, fuera)
    if huerfanas:
        raise ValueError("rms_deposit_unit: %s fichas sin albarán de salida hecho; revisar antes de migrar" % huerfanas)
