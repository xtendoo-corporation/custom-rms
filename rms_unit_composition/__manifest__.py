{
    'name': 'RMS Composición de equipos y paquetes de 2ª mano',
    'version': '19.0.1.0.2',
    'summary': 'Qué lleva dentro cada unidad, qué le acompaña y paquetes de 2ª mano (fase 1: solo registro)',
    'description': """
Fase 1: registro, historial y reservas lógicas. No genera movimientos de stock.

* Composición de una unidad (stock.lot): piezas que lleva dentro y accesorios que
  le acompañan (flight case, etc.), declaradas o verificadas, con historial.
* Paquetes de 2ª mano con precio total a mano, aprobación de Dirección y
  bloqueo del primer presupuesto que los coge.
    """,
    'category': 'Inventory/Inventory',
    'author': 'RMS Pro Audio',
    'website': 'https://www.rmsproaudio.com',
    'license': 'LGPL-3',
    'depends': ['stock', 'sale_management', 'mail', 'rms_product_state', 'rms_sale_reservation'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/unit_component_views.xml',
        'wizards/wizard_views.xml',
        'views/stock_lot_views.xml',
        'views/unit_bundle_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
