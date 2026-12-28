"""RMS · deshace aplicar.py a partir de su CSV. IDEMPOTENTE.

    cat comun.py revertir.py | docker exec -i -e CONFIRMAR_BD=<bd> \\
        -e RUTA_CSV=<csv> <contenedor> odoo shell --no-http -d <bd> --log-level=error

Devuelve a «order» los bienes marcados «cambia=si» que sigan en «delivery» y
recalcula los pedidos confirmados que queden desfasados. No desinstala el módulo:
mientras esté instalado, los bienes NUEVOS seguirán naciendo con «delivery».
"""

# ruff: noqa: F821  -- `env` lo define odoo shell; el resto, comun.py
if "COMUN_CARGADO" not in globals():
    raise SystemExit("Ejecuta: cat comun.py revertir.py | ... odoo shell ...")

exigir_base_confirmada()
ruta, filas = leer_csv()
if not ruta:
    raise SystemExit("ABORTADO: indica RUTA_CSV (el de aplicar.py). Nada cambiado.")

try:
    print(f"BASE DE DATOS: {env.cr.dbname}  CSV: {ruta}")
    ids = [
        int(fila["id"])
        for fila in filas
        if fila["cambia"] == "si" and fila["politica_anterior"] == POLITICA_PEDIDO
    ]
    plantillas = (
        Plantilla.browse(ids)
        .exists()
        .filtered(lambda plantilla: plantilla.invoice_policy == POLITICA_ENTREGADO)
    )
    cambiar_politica(plantillas, POLITICA_PEDIDO)
    print(f"Productos devueltos a «order»: {len(plantillas)}")

    pedidos = lineas_desfasadas().order_id
    recalcular_pedidos(pedidos)
    print(f"Pedidos confirmados recalculados: {len(pedidos)}")
    env.cr.commit()
    print("REVERTIDO")
except BaseException:
    env.cr.rollback()
    print("ERROR: se ha deshecho todo, no se ha cambiado nada")
    raise
