{
    'name': 'RMS Equipos por estado',
    'version': '19.0.1.1.1',
    'category': 'Sales/Sales',
    'summary': 'Consulta de unidades por estado',
    'license': 'LGPL-3',
    'depends': ['rms_product_state', 'rms_stock_count_session', 'rms_sale_unit_state'],
    'data': [
        'security/ir.model.access.csv',
        'security/board_security.xml',
        'views/unit_state_board_views.xml',
        'views/add_to_quote_views.xml',
    ],
    'uninstall_hook': 'uninstall_hook',
    'application': False,
    'installable': True,
}
