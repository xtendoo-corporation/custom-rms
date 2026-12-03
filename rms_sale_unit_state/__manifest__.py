{
    'name': 'RMS Descuentos por estado de unidad',
    'version': '19.0.1.3.1',
    'summary': 'Descuentos configurables para unidades de 2ª Mano y Ex-Demo',
    'category': 'Sales/Sales',
    'author': 'RMS Pro Audio',
    'license': 'LGPL-3',
    'depends': ['rms_product_state'],
    'data': ['views/res_config_settings_views.xml', 'views/stock_lot_views.xml',
             'views/selector_labels_views.xml', 'views/selector_views.xml'],
    'assets': {'web.assets_backend': [
        'rms_sale_unit_state/static/src/xml/selector_labels.xml',
        'rms_sale_unit_state/static/src/js/selector_click.js',
        'rms_sale_unit_state/static/src/js/state_radio.js',
    ]},
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
