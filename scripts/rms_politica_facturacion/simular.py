"""RMS · simulación: qué cambiaría al facturar lo entregado. NO ESCRIBE NADA.

    cat comun.py simular.py | docker exec -i <contenedor> \\
        odoo shell --no-http -d <bd> --log-level=error
"""

# ruff: noqa: F821  -- `env` lo define odoo shell; el resto, comun.py
if "COMUN_CARGADO" not in globals():
    raise SystemExit("Ejecuta: cat comun.py simular.py | ... odoo shell ...")

try:
    print(f"BASE DE DATOS: {env.cr.dbname}")
    print(f"Módulo {MODULO} instalado: {'sí' if modulo_instalado() else 'NO'}")
    politica_ajustes = env["ir.default"]._get("product.template", "invoice_policy")
    print(f"Política de Ajustes de Ventas: {politica_ajustes or '(sin valor)'}")
    imprimir_recuento("Productos por tipo, estado y política")

    bienes = bienes_por_cambiar()
    activos = bienes.filtered("active")
    print(
        f"== Bienes que pasarían a «delivery»: {len(bienes)}"
        f" (activos {len(activos)}, archivados {len(bienes - activos)})"
    )
    print("   Servicios y combos: no se tocan.")

    lineas = lineas_desfasadas(POLITICA_ENTREGADO)
    pedidos = lineas.order_id.sorted("name")
    de_mas = facturado_de_mas(lineas)
    print(
        f"== Pedidos confirmados afectados: {len(pedidos)}"
        f" (líneas de bienes: {len(lineas)})"
    )
    print(f"   Facturados por encima de lo entregado: {len(de_mas)}.")
    print("   aplicar.py no los recalcula salvo INCLUIR_FACTURADO_DE_MAS=1:")
    print("   quedarían «a facturar» en negativo, es decir, propondrían un abono.")
    for pedido in pedidos:
        marca = "  [FACTURADO DE MÁS]" if pedido in de_mas else ""
        print(f"   {pedido.name:<14} facturación: {pedido.invoice_status:<11}{marca}")
        for linea in lineas & pedido.order_line:
            print(describir_linea(linea, POLITICA_ENTREGADO))
        servicios = lineas_servicio_a_facturar(pedido)
        if servicios:
            print(f"      seguirá «a facturar» por: {nombres_productos(servicios)}")

    print("== Pedidos conocidos")
    for nombre in PEDIDOS_CONOCIDOS:
        pedido = Pedido.search([("name", "=", nombre)])
        if not pedido:
            print(f"   {nombre}: NO EXISTE en esta base")
            continue
        print(
            f"   {nombre}  estado: {pedido.state}"
            f"  facturación: {pedido.invoice_status}"
            f"  afectado: {'sí' if pedido in pedidos else 'no'}"
        )
        for linea in pedido.order_line.filtered(lambda linea: not linea.display_type):
            es_bien = linea.product_id.type == TIPO_BIEN
            print(describir_linea(linea, POLITICA_ENTREGADO if es_bien else None))
finally:
    env.cr.rollback()
    print("SIMULACIÓN: no se ha escrito nada")
