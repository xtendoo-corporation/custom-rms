{
    'name': 'RMS Product States',
    'version': '19.0.1.4.0',
    'summary': 'Manage custom product states (New, Demo, Ex-Demo, Second Hand, Discontinued) and lot pricing rules.',
    'description': """
This module adds a product state classification to Odoo.
It controls lot-level pricing and discounts, blocks demo item sales,
and automates the archiving of discontinued products with depleted stock.
    """,
    'category': 'Sales/Inventory',
    'author': 'RMS Pro Audio',
    'website': 'https://www.rmsproaudio.com',
    'depends': [
        'product',
        'stock',
        'sale_stock',
        'product_pricelist_triple_discount',
    ],
    'data': [
        'security/ir.model.access.csv',
        'security/serial_security.xml',
        'data/product_state_data.xml',
        'views/product_state_views.xml',
        'views/product_template_views.xml',
        'views/stock_lot_views.xml',
        'views/sale_order_views.xml',
        'views/res_config_settings_views.xml',
        'views/stock_move_line_views.xml',
        'views/stock_quant_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'rms_product_state/static/src/js/serial_selector_button/serial_selector_button.js',
            'rms_product_state/static/src/js/serial_selector_button/serial_selector_button.xml',
            'rms_product_state/static/src/js/serial_selector_button/serial_selector_button.scss',
            'rms_product_state/static/src/js/serial_selector_button/selector_click.js',
            'rms_product_state/static/src/js/serial_availability_picker/serial_availability_picker.js',
            'rms_product_state/static/src/js/serial_availability_picker/serial_availability_picker.xml',
        ],
    },
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
