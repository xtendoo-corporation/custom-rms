{
    'name': 'RMS Equipos por estado',
    'version': '19.0.1.0.1',
    'category': 'Sales/Sales',
    'summary': 'Consulta de unidades por estado',
    'license': 'LGPL-3',
    'depends': ['rms_product_state', 'rms_stock_count_session'],
    'data': [
        'security/ir.model.access.csv',
        'security/board_security.xml',
        'views/unit_state_board_views.xml',
    ],
    'application': False,
    'installable': True,
}
