"""RMS · pasa todos los bienes a «facturar lo entregado». IDEMPOTENTE.

    cat comun.py aplicar.py | docker exec -i -e CONFIRMAR_BD=<bd> <contenedor> \\
        odoo shell --no-http -d <bd> --log-level=error

1. Exige CONFIRMAR_BD igual al nombre de la base y rms_sale_invoicing instalado.
2. Guarda en DIRECTORIO_CSV id, tipo y política de todas las plantillas.
3. Pasa a «delivery» los bienes, archivados incluidos, sin mensajes de seguimiento.
4. Recalcula «a facturar» y el estado de facturación de los pedidos confirmados
   desfasados. Los facturados por encima de lo entregado no se recalculan salvo
   INCLUIR_FACTURADO_DE_MAS=1.
Todo va en una única transacción: si algo falla, no se confirma nada.
"""

# ruff: noqa: F821  -- `env` lo define odoo shell; el resto, comun.py
if "COMUN_CARGADO" not in globals():
    raise SystemExit("Ejecuta: cat comun.py aplicar.py | ... odoo shell ...")

exigir_base_confirmada()
if not modulo_instalado():
    raise SystemExit(f"ABORTADO: instala antes {MODULO}. No se ha cambiado nada.")
incluir_de_mas = os.environ.get("INCLUIR_FACTURADO_DE_MAS") == "1"

try:
    print(f"BASE DE DATOS: {env.cr.dbname}")
    bienes = bienes_por_cambiar()
    if bienes:
        print(f"Copia del estado anterior: {guardar_csv()}")
        activos = bienes.filtered("active")
        cambiar_politica(bienes, POLITICA_ENTREGADO)
        print(
            f"Bienes pasados a «delivery»: {len(bienes)}"
            f" (activos {len(activos)}, archivados {len(bienes - activos)})"
        )
    else:
        print("Ningún bien que cambiar: ya estaban en «delivery». No se genera CSV.")

    lineas = lineas_desfasadas()
    de_mas = Pedido.browse() if incluir_de_mas else facturado_de_mas(lineas)
    a_recalcular = lineas.order_id - de_mas
    recalcular_pedidos(a_recalcular)
    print(f"Pedidos confirmados recalculados: {len(a_recalcular)}")
    if de_mas:
        print(f"NO recalculados por estar facturados de más: {len(de_mas)}")
        for pedido in de_mas.sorted("name"):
            print(f"   {pedido.name}")

    env.cr.commit()
    print("APLICADO")
except BaseException:
    env.cr.rollback()
    print("ERROR: se ha deshecho todo, no se ha cambiado nada")
    raise
