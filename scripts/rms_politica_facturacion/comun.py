"""RMS · política de facturación «lo entregado»: funciones comunes de los scripts.

Se antepone a cada script al ejecutarlo en ``odoo shell`` (ver README.md)::

    cat comun.py simular.py | docker exec -i <contenedor> \\
        odoo shell --no-http -d <bd> --log-level=error
"""

# ruff: noqa: F821  -- `env` lo define odoo shell
import csv
import os
from datetime import datetime

from odoo.tools import float_compare, split_every

MODULO = "rms_sale_invoicing"
TIPO_BIEN = "consu"
POLITICA_ENTREGADO = "delivery"
POLITICA_PEDIDO = "order"
PEDIDOS_CONOCIDOS = ("A21159", "A21922", "A21989", "A22100", "A22123")
DIRECTORIO_CSV = "/var/lib/odoo/rms_politica_facturacion"
COLUMNAS_CSV = (
    "id",
    "referencia",
    "nombre",
    "tipo",
    "activo",
    "politica_anterior",
    "cambia",
)
TAMANO_LOTE = 500
REDONDEO_POR_DEFECTO = 0.001
COMUN_CARGADO = True

Plantilla = env["product.template"].sudo().with_context(active_test=False)
Pedido = env["sale.order"].sudo().with_context(active_test=False)
Linea = env["sale.order.line"].sudo().with_context(active_test=False)


def modulo_instalado():
    return bool(
        env["ir.module.module"]
        .sudo()
        .search_count([("name", "=", MODULO), ("state", "=", "installed")])
    )


def exigir_base_confirmada():
    """Aborta si CONFIRMAR_BD no es exactamente el nombre de la base de datos."""
    escrita = os.environ.get("CONFIRMAR_BD", "")
    if escrita != env.cr.dbname:
        raise SystemExit(
            f"ABORTADO: CONFIRMAR_BD={escrita!r} no coincide con la base de datos "
            f"{env.cr.dbname!r}. No se ha cambiado nada."
        )


def bienes_por_cambiar():
    """Bienes (activos y archivados) que no facturan lo entregado."""
    return Plantilla.search(
        [("type", "=", TIPO_BIEN), ("invoice_policy", "!=", POLITICA_ENTREGADO)]
    )


def imprimir_recuento(titulo):
    """Número de plantillas por tipo, estado y política."""
    grupos = Plantilla._read_group(
        [], groupby=["type", "active", "invoice_policy"], aggregates=["__count"]
    )
    print(f"== {titulo}")
    for tipo, activo, politica, total in sorted(
        grupos, key=lambda grupo: tuple(str(valor) for valor in grupo)
    ):
        estado = "activo" if activo else "archivado"
        print(f"   {tipo:<8} {estado:<10} {politica or '(vacía)':<9} {total:6d}")


def cantidad_esperada(linea, politica=None):
    """Cantidad a facturar que corresponde a la línea con ``politica``.

    Sin ``politica`` se usa la que tiene ahora el producto.
    """
    politica = politica or linea.product_id.invoice_policy
    if politica == POLITICA_PEDIDO:
        return linea.product_uom_qty - linea.qty_invoiced
    return linea.qty_delivered - linea.qty_invoiced


def _redondeo(linea):
    return linea.product_uom_id.rounding or REDONDEO_POR_DEFECTO


def lineas_desfasadas(politica=None):
    """Líneas de bienes confirmadas cuyo «a facturar» no cuadra con ``politica``.

    Solo pueden diferir las líneas con cantidad pedida distinta de la entregada:
    se preseleccionan por SQL y se comparan con el redondeo de su unidad.
    """
    env.cr.execute(
        """
        SELECT line.id
          FROM sale_order_line line
          JOIN product_product product ON product.id = line.product_id
          JOIN product_template template ON template.id = product.product_tmpl_id
         WHERE line.state = 'sale'
           AND line.display_type IS NULL
           AND template.type = %s
           AND line.product_uom_qty <> line.qty_delivered
        """,
        (TIPO_BIEN,),
    )
    candidatas = Linea.browse([fila[0] for fila in env.cr.fetchall()])
    return candidatas.filtered(
        lambda linea: float_compare(
            linea.qty_to_invoice,
            cantidad_esperada(linea, politica),
            precision_rounding=_redondeo(linea),
        )
    )


def facturado_de_mas(lineas):
    """Pedidos con alguna de ``lineas`` facturada por encima de lo entregado."""
    return lineas.filtered(
        lambda linea: (
            float_compare(
                linea.qty_invoiced,
                linea.qty_delivered,
                precision_rounding=_redondeo(linea),
            )
            > 0
        )
    ).order_id


def describir_linea(linea, politica=None):
    referencia = (linea.product_id.default_code or linea.product_id.name or "")[:20]
    return (
        f"      {referencia:<20} pedido {linea.product_uom_qty:8.2f}"
        f" entregado {linea.qty_delivered:8.2f}"
        f" facturado {linea.qty_invoiced:8.2f}"
        f"  a facturar {linea.qty_to_invoice:8.2f}"
        f" -> {cantidad_esperada(linea, politica):8.2f}"
    )


def lineas_servicio_a_facturar(pedido):
    return pedido.order_line.filtered(
        lambda linea: (
            not linea.display_type
            and linea.product_id.type != TIPO_BIEN
            and linea.invoice_status == "to invoice"
        )
    )


def nombres_productos(lineas):
    return ", ".join(lineas.mapped(lambda linea: linea.product_id.display_name))


def guardar_csv():
    """Guarda id, tipo y política de TODAS las plantillas antes de cambiar nada."""
    os.makedirs(DIRECTORIO_CSV, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    ruta = os.path.join(
        DIRECTORIO_CSV, f"politica_facturacion_{env.cr.dbname}_{marca}.csv"
    )
    with open(ruta, "w", newline="", encoding="utf-8") as fichero:
        escritor = csv.writer(fichero)
        escritor.writerow(COLUMNAS_CSV)
        for plantilla in Plantilla.search([], order="id"):
            cambia = (
                plantilla.type == TIPO_BIEN
                and plantilla.invoice_policy != POLITICA_ENTREGADO
            )
            escritor.writerow(
                (
                    plantilla.id,
                    plantilla.default_code or "",
                    plantilla.name or "",
                    plantilla.type,
                    int(plantilla.active),
                    plantilla.invoice_policy or "",
                    "si" if cambia else "no",
                )
            )
        fichero.flush()
        os.fsync(fichero.fileno())
    return ruta


def leer_csv():
    ruta = os.environ.get("RUTA_CSV")
    if not ruta:
        return None, []
    with open(ruta, newline="", encoding="utf-8") as fichero:
        return ruta, list(csv.DictReader(fichero))


def cambiar_politica(plantillas, politica):
    """Escribe la política por lotes y sin mensajes de seguimiento."""
    for lote in split_every(TAMANO_LOTE, plantillas.ids):
        Plantilla.browse(lote).with_context(
            tracking_disable=True, mail_notrack=True
        ).write({"invoice_policy": politica})


def recalcular_pedidos(pedidos):
    for lote in split_every(TAMANO_LOTE, pedidos.ids):
        Pedido.browse(lote)._rms_recompute_invoicing()
