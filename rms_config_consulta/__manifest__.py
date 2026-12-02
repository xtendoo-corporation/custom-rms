{
    'name': 'RMS Consulta de configuración (Ajustes y Facturación)',
    'version': '19.0.1.1.0',
    'category': 'Hidden/Tools',
    'summary': 'Grupo que muestra los menús de Ajustes › Compañías y Facturación › Configuración '
               'sin dar permisos de administración.',
    'description': """
Grupo «RMS - Consulta de configuración». Solo añade VISIBILIDAD de menús
(Ajustes y Facturación › Configuración). No concede ACL de escritura: cada
usuario conserva los permisos que ya tenía en los modelos (lectura de diarios,
plan contable, etc.), por lo que no puede modificar la configuración.
    """,
    'author': 'Custom RMS',
    'license': 'LGPL-3',
    'depends': ['account', 'contacts', 'stock'],
    'data': [
        'security/security.xml',
        'data/menus.xml',
    ],
    'installable': True,
    'application': False,
}
