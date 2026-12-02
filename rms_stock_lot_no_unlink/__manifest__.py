{
    'name': 'RMS Lotes/series: crear y modificar sí, borrar solo gestor',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Inventory',
    'summary': 'Los usuarios de Inventario crean y modifican lotes/números de serie, '
               'pero solo el responsable de Inventario puede borrarlos.',
    'description': """
La ACL 634 del núcleo (``stock.lot user``) da create/write/unlink a Inventario/Usuario
y las ACL son aditivas, así que no se puede quitar el borrado desde un CSV.
Este módulo bloquea ``unlink`` de stock.lot salvo para Inventario/Administrador
(y para código con sudo/superusuario: limpiezas internas, tests).
    """,
    'author': 'Custom RMS',
    'license': 'LGPL-3',
    'depends': ['stock'],
    'installable': True,
    'application': False,
}
