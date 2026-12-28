# RMS · Facturar lo entregado

Los productos **almacenables** («Controlar inventario» marcado) se facturan por la
cantidad entregada. El resto (servicios y consumibles sin stock) sigue como en
Odoo estándar: por la cantidad pedida.

- Al crear un producto, a mano, por importación o por código, la política se
  decide así. Un valor indicado expresamente se respeta.
- Al marcar o desmarcar «Controlar inventario» en la ficha, la política cambia
  con él.
- Al instalar, los almacenables existentes, archivados incluidos, pasan a
  «lo entregado» sin mensajes de seguimiento.
- En Ajustes de Ventas se oculta «Política de facturación»: Odoo la aplica igual
  a todos los productos, también a los servicios, y aquí ya no decide nada.

La facturación por lo entregado es la estándar de Odoo; el módulo solo decide qué
política tiene cada producto.

Los pedidos ya confirmados no se recalculan: Odoo no lo hace al cambiar la
política de un producto.
