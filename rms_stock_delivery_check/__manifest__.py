{
    'name': 'RMS Checklist de salida con pistola',
    'version': '19.0.2.8.0',
    'category': 'Inventory/Inventory',
    'summary': 'Checklist de salida: cada caja se lee con la pistola y pone en verde su línea '
               'del albarán. Paquetes de 2ª mano y depósitos en clientes (salida y vuelta).',
    'description': """
Checklist de salida con pistola
===============================

* Botón "Abrir checklist" en los albaranes de salida: el operario lee el nº de
  serie de cada caja y la línea se pone en verde. Nada sale sin coincidir
  producto + nº de serie con el albarán y estar en stock en el origen.
* Verde: correcto. Ámbar: lo decide un administrador (estado distinto al
  pedido, nº de serie distinto al fijado, paquete de 2ª mano incompleto, 2ª
  mano sin paquete autorizado). Rojo: bloqueado (Demo en una venta, no está en
  el albarán, no está en stock, ya salió). Gris: código de producto / EAN.
* Ex-Demo y 2ª mano: casilla "Revisado" obligatoria por unidad.
* Envío incompleto: lo decide el administrador (con o sin pendiente).
* Paquetes de 2ª mano autorizados por Dirección (rms.used.pack).
* Depósitos en clientes sobre las cesiones (stock_cession): salida y vuelta
  con checklist. Lo que hay en casa del cliente NO se apunta aparte: sale del
  stock real (stock.quant) de la ubicación de cada cliente y de los albaranes.
* Alta de depósito de cliente en un clic (ubicación + ruta + regla), tipos de
  operación DEP/ENV, DEP/VUE y DEP/VTA por sociedad, y facturar según entregado
  en las líneas vendidas desde un depósito. Todo con el flujo estándar de Odoo.
* Elegir series del cliente con casillas (vuelta DEP/VUE y venta DEP/VTA): listado de los nº de
  serie que tiene en depósito (producto, serie, fecha de salida), con buscador y «marcar todos»;
  cada marca pasa al checklist como una lectura normal. El escaneo y el tecleo siguen igual.
* Enviar a depósito desde el pedido de venta (o desde su entrega pendiente): se eligen los nº de serie
  del almacén, se crea un depósito vinculado al pedido y, al validar su salida, la entrega del pedido
  pasa a salir de la ubicación del cliente (DEP/VTA) con esos nº de serie ya leídos. Si el cliente
  devuelve, la entrega vuelve al almacén normal; si compra, se valida la entrega del pedido.
* Todo desde el pedido: «Enviar a depósito», «El cliente lo compra» y «Vuelve al almacén» abren un diálogo con las
  series ya marcadas; si todo sale en verde se valida en el acto (sin pistola) y si no se abre el checklist. En
  los depósitos «Validar» junta «He terminado» y «Validar» (las salidas normales a cliente siguen en dos pasos), y
  la venta parcial desde depósito no necesita administrador.
* Columna «Entrada/Salida» en la trazabilidad (movimientos de producto/serie): Entrada, Salida, Interno
  o Fuera del almacén según ubicación origen/destino y nuestro almacén; con filtros y agrupación.
* Documentos PDF de depósito: entrega (firma del cliente) y devolución (firma
  en almacén), una hoja por albarán de vuelta.
* Checklist obligatorio por tipo de operación solo con nº de serie; un
  responsable de inventario puede validar sin checklist indicando el motivo.
* Aviso diario de depósitos largos (días configurables) al comercial del cliente.
* Todas las lecturas quedan guardadas; lo inesperado queda como incidencia.
* Una lectura nunca se pierde en silencio: se guarda en el aparato hasta que el
  servidor la confirma (sin conexión, error del servidor o sesión caducada se
  reintenta sola y se ve como «Pendiente de enviar»); reenviarla no la duplica.
  No se puede terminar ni validar con lecturas sin enviar o con error.
    """,
    'author': 'Custom RMS',
    'license': 'LGPL-3',
    'depends': ['stock', 'sale_stock', 'purchase_stock', 'rms_product_state', 'stock_cession',
                'rms_stock_lot_label_print', 'rms_scan_queue'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'report/delivery_serials_report.xml',
        'report/deposit_report.xml',
        'views/stock_picking_views.xml',
        'views/stock_lot_views.xml',
        'views/stock_move_line_views.xml',
        'views/delivery_scan_views.xml',
        'views/used_pack_views.xml',
        'views/stock_cession_views.xml',
        'views/deposit_serial_pick_views.xml',
        'views/sale_order_views.xml',
        'views/deposit_order_views.xml',
        'views/res_partner_views.xml',
        'views/menus.xml',
        'views/res_config_settings_views.xml',
        'data/cron_data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'rms_stock_delivery_check/static/src/delivery_check/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
