{
    'name': 'RMS Productos de costes en destino',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Inventory',
    'summary': 'Productos genéricos de costes en destino (aranceles, transportes de compras, impuesto al plástico) con su cuenta de gasto.',
    'description': """
Productos de costes en destino (landed costs) de RMS
====================================================

Crea tres productos de tipo servicio, marcados como «coste en destino»
(sin stock) (compartidos entre compañías) y con la cuenta de gasto acordada con contabilidad, asignada en cada compañía donde exista:

* Aranceles aduaneros -> 600000100
* Transportes de compras -> 600000200
* Impuestos al plástico -> 600000300

Los datos son ``noupdate``: lo que se cambie después a mano no se pisa en
las actualizaciones del módulo. Si una cuenta no existe en la compañía no se
inventa: el producto queda sin cuenta de gasto propia (hereda la de la
categoría) hasta que se cree la cuenta.
""",
    'author': 'Xtendoo',
    'website': 'https://www.xtendoo.es',
    'license': 'AGPL-3',
    'depends': ['stock_landed_costs', 'purchase'],
    'data': ['data/product_data.xml'],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
