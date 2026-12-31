# -*- coding: utf-8 -*-
{
    'name': 'RMS Solicitud de alta de cliente',
    'version': '19.0.1.1.0',
    'category': 'Sales',
    'summary': 'Solo Administración da de alta clientes: el resto los pide con una solicitud que Administración revisa. Las personas y direcciones de entrega de un cliente existente se crean al momento. Los pedidos de clientes nuevos exigen la ficha completa (los demás, aviso)',
    'author': 'Custom RMS',
    'depends': ['rms_ventas_restriccion_comerciales', 'crm', 'sale', 'account', 'mail'],
    'data': [
        'security/res_groups.xml',
        'security/ir.model.access.csv',
        'security/partner_request_security.xml',
        'data/ir_sequence_data.xml',
        'wizard/partner_request_reject_views.xml',
        'views/partner_request_views.xml',
        'views/crm_lead_views.xml',
        'views/sale_order_views.xml',
        'views/res_partner_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
