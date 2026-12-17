{
    'name': 'RMS Reservas al presupuestar',
    'version': '19.0.1.0.0',
    'summary': 'Las series de un presupuesto quedan reservadas con fecha límite (días laborables), ampliable y con gracia.',
    'description': """
Reserva con caducidad de las unidades (nº de serie) que entran en un presupuesto:
24 h laborables (= 1 día laborable) por defecto, ampliable por el comercial hasta 5 días
laborables y por el administrador de ventas sin tope. Al caducar: aviso y 2 h laborables de
gracia; después se liberan las unidades (el presupuesto sigue vivo).
Incluye la API de consulta (``rms_held``, ``_rms_holding_info``) que consumen los paquetes.
    """,
    'category': 'Sales',
    'author': 'RMS Pro Audio',
    'website': 'https://www.rmsproaudio.com',
    'depends': ['rms_product_state', 'resource', 'mail', 'sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'data/mail_activity_type.xml',
        'data/ir_cron.xml',
        'security/serial_security.xml',
        'views/sale_order_views.xml',
        'views/reservation_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
