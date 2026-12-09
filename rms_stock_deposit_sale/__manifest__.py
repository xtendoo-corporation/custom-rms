{
    'name': 'RMS Depósito de venta (alta de cliente, tipos de operación, cierre de ficha)',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Inventory',
    'summary': 'Automatiza el depósito de venta con el flujo estándar de Odoo: alta de cliente en un clic '
               '(ubicación + ruta + regla), tipos DEP/ENV, DEP/VUE y DEP/VTA por sociedad, facturar según '
               'entregado y ficha del depósito siempre al día.',
    'description': """
Depósito de venta (RMS)
=======================

Sobre ``stock_cession`` + ``rms_stock_delivery_check``; no inventa nada que Odoo ya haga:

* **Alta de depósito de cliente** (Inventario › Depósitos en clientes, o botón en el cliente): crea la
  ubicación hija de «Depósitos en clientes», la ruta seleccionable en la línea del pedido y su regla pull.
  Idempotente. Funciona por sociedad (ubicación, ruta y tipos son de la compañía; el cliente es compartido).
* **Tipos de operación propios** por sociedad y almacén: «Envío a depósito» (DEP/ENV), «Vuelta de
  depósito» (DEP/VUE) y «Venta desde depósito» (DEP/VTA). Los albaranes de los depósitos usan DEP/ENV y DEP/VUE.
* **Facturar según entregado** en las líneas con una ruta de depósito: el pedido no aparece «A facturar»
  hasta que el albarán DEP/VTA está validado (sin tocar la política de los productos).
* **Ficha al día**: al validar (o regularizar) una salida desde la ubicación del cliente, la unidad de
  «Qué hay en casa de los clientes» pasa a «Vendido» / «Regularizado» (parcialmente si procede).
""",
    'author': 'Custom RMS',
    'license': 'LGPL-3',
    'depends': ['stock', 'sale_stock', 'stock_cession', 'rms_stock_delivery_check'],
    'data': [
        'security/ir.model.access.csv',
        'views/stock_route_views.xml',
        'views/stock_cession_views.xml',
        'views/res_partner_views.xml',
        'wizard/deposit_setup_wizard_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
}
