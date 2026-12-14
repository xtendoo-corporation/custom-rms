def migrate(cr, version):
    """Los depósitos que ya existen quedan SIN marca (tipo de depósito vacío): crear la columna aquí evita que
    el ORM les rellene el valor por defecto («Préstamo»). Se marcan a mano al editarlos."""
    cr.execute("ALTER TABLE stock_cession ADD COLUMN IF NOT EXISTS rms_deposit_kind varchar")
