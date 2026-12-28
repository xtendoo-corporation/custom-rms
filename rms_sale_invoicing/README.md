# RMS · Facturar lo entregado

RMS Proaudio solo factura lo entregado. Este módulo hace que los **bienes**
(`type = 'consu'`) usen la política de facturación «Cantidades entregadas»
(`invoice_policy = 'delivery'`) sin cambiar el comportamiento de los servicios.

## Qué hace

- Los bienes nuevos nacen con «delivery», se creen a mano, por importación
  (`rms_product_import`) o por código. Un valor indicado expresamente en
  `create()` o en el contexto (`default_invoice_policy`) se respeta.
- Cambiar el tipo de un producto no devuelve un bien a «order». Si un producto
  pasa de bien a servicio (también en el formulario, que empieza como bien),
  vuelve a «order», que es lo que daba el cálculo estándar.
- Los servicios nuevos siguen naciendo con «order». El producto de descuento de
  Odoo exige ser servicio con «order».
- Ajustes de Ventas › Política de facturación queda en «Facturar lo entregado» y
  pasa a referirse a los bienes. Si se cambia ahí, los bienes nuevos toman el
  valor elegido; los servicios no.
- Añade `sale.order._rms_recompute_invoicing()`: Odoo no recalcula los pedidos
  confirmados al cambiar la política de un producto (a propósito), y este método
  lo fuerza (cantidad e importe a facturar y estado de facturación).

## Lo que NO hace

- No cambia los productos existentes: eso lo hace el script puntual
  `scripts/rms_politica_facturacion`.
- No cambia los servicios: queda pendiente de que lo decida el cliente.
- No toca el parámetro `sale.automatic_invoice` (factura automática al cobrar
  online), que Odoo desactiva cuando se guarda Ajustes con «Facturar lo entregado».

## Detalle técnico

Odoo guarda la política de Ajustes como un único `ir.default` de
`product.template`, igual para bienes y servicios, y `_compute_invoice_policy`
pone «order» en todo bien. El módulo quita ese valor de `default_get` (salvo que
venga en el contexto) y amplía el cálculo con `super()` para que la política la
decida el tipo de producto.

Al desinstalar, Ajustes vuelve a «order» (valor estándar de Odoo). Los productos
conservan la política que tengan.
