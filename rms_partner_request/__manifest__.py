# -*- coding: utf-8 -*-
{
    'name': 'RMS Solicitud de alta de cliente',
    'version': '19.0.1.0.0',
    'category': 'Sales',
    'summary': 'Los comerciales piden el alta de clientes y contactos con una solicitud; administración la revisa y crea el contacto',
    'author': 'Custom RMS',
    'depends': ['rms_ventas_restriccion_comerciales', 'crm', 'sale', 'mail'],
    'data': [
        'security/res_groups.xml',
        'security/ir.model.access.csv',
        'security/partner_request_security.xml',
        'data/ir_sequence_data.xml',
        'wizard/partner_request_reject_views.xml',
        'views/partner_request_views.xml',
        'views/crm_lead_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
