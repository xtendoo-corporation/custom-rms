"""RMS · comprueba el resultado de aplicar.py. NO ESCRIBE NADA.

    cat comun.py verificar.py | docker exec -i -e RUTA_CSV=<csv> <contenedor> \\
        odoo shell --no-http -d <bd> --log-level=error

RUTA_CSV es el CSV que generó aplicar.py. Sin él no se comprueba que los servicios
no hayan cambiado (se avisa).
"""

# ruff: noqa: F821  -- `env` lo define odoo shell; el resto, comun.py
if "COMUN_CARGADO" not in globals():
    raise SystemExit("Ejecuta: cat comun.py verificar.py | ... odoo shell ...")

MAXIMO_LINEAS_LISTADAS = 50
problemas = []
try:
    print(f"BASE DE DATOS: {env.cr.dbname}")
    imprimir_recuento("Productos por tipo, estado y política")

    pendientes = bienes_por_cambiar()
    print(f"1. Bienes que no facturan lo entregado: {len(pendientes)}")
    if pendientes:
        problemas.append(f"quedan {len(pendientes)} bienes sin «delivery»")

    ruta, filas = leer_csv()
    if ruta:
        anteriores = {
            int(fila["id"]): fila["politica_anterior"]
            for fila in filas
            if fila["tipo"] != TIPO_BIEN
        }
        cambiados = (
            Plantilla.browse(list(anteriores))
            .exists()
            .filtered(lambda p: (p.invoice_policy or "") != anteriores[p.id])
        )
        print(f"2. Servicios/combos con otra política que en {ruta}: {len(cambiados)}")
        for plantilla in cambiados:
            print(
                f"   {plantilla.id} {plantilla.display_name}:"
                f" {anteriores[plantilla.id]} -> {plantilla.invoice_policy}"
            )
        if cambiados:
            problemas.append(f"{len(cambiados)} servicios han cambiado de política")
    else:
        print("2. AVISO: sin RUTA_CSV no se comprueban los servicios")

    print("3. Pedidos conocidos")
    for nombre in PEDIDOS_CONOCIDOS:
        pedido = Pedido.search([("name", "=", nombre)])
        if not pedido:
            print(f"   {nombre}: NO EXISTE en esta base")
            continue
        sin_entregar = pedido.order_line.filtered(
            lambda linea: linea.product_id.type == TIPO_BIEN and not linea.qty_delivered
        )
        mal = sin_entregar.filtered("qty_to_invoice")
        print(
            f"   {nombre}  facturación: {pedido.invoice_status:<11}"
            f" bienes sin entregar: {len(sin_entregar)}"
            f"  con algo a facturar: {len(mal)}"
        )
        for linea in mal:
            print(describir_linea(linea))
        if mal:
            problemas.append(f"{nombre}: bienes sin entregar con algo a facturar")
        servicios = lineas_servicio_a_facturar(pedido)
        if servicios:
            print(f"      sigue «a facturar» por: {nombres_productos(servicios)}")

    lineas = lineas_desfasadas()
    de_mas = facturado_de_mas(lineas)
    resto = lineas.filtered(lambda linea: linea.order_id not in de_mas)
    print(
        f"4. Líneas de bienes con «a facturar» desfasado: {len(resto)}"
        f" (más {len(lineas - resto)} en pedidos facturados de más)"
    )
    for linea in resto[:MAXIMO_LINEAS_LISTADAS]:
        print(f"   {linea.order_id.name}{describir_linea(linea)}")
    if resto:
        problemas.append(f"{len(resto)} líneas de bienes sin recalcular")
    if de_mas:
        nombres = ", ".join(de_mas.mapped("name"))
        print(f"   Facturados de más, sin recalcular a propósito: {nombres}")
finally:
    env.cr.rollback()

if problemas:
    print("HAY PROBLEMAS:")
    for problema in problemas:
        print(f" - {problema}")
else:
    print("VERIFICACIÓN CORRECTA")
