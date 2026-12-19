# rms_product_state

Estados de producto (catálogo: En catálogo / Descontinuado) y de unidad/nº de serie
(Nuevo, Demo, Ex-Demo, 2ª Mano) para RMS.

## Precio de 2ª Mano y Ex-Demo (19.0.1.3.0)

- El **precio de la serie** (`stock.lot.custom_price`, «Precio de venta neto» en la ficha) es la
  **base neta** de la línea: `price_unit` = precio de la serie (media si la línea lleva varias series
  con precios distintos). Es obligatorio (> 0) para presupuestar o vender 2ª Mano / Ex-Demo.
- **No hay descuento propio del estado** (se eliminó el 10 % fijo, `product.state.default_discount`).
  El único descuento es el estándar de la **tarifa del cliente** (`product_pricelist_triple_discount`:
  descuentos 1-3 de la regla), aplicado sobre el precio de la serie. Cliente con tarifa del 10 % →
  neto × 0,9; cliente sin descuento → el neto.
- El precio de línea sigue siendo editable (no se pisa mientras `price_unit != technical_price_unit`);
  los comerciales no pueden editar precio ni descuento.
- Migración 19.0.1.3.0: elimina el campo/columna `product_state.default_discount` y parámetros
  huérfanos. Las líneas ya existentes conservan el descuento que tenían.

## Descontinuado se queda en su categoría (19.0.1.4.0)

- Pasar un producto a **Descontinuado** no cambia su categoría: sigue en `Marca / Familia`. La
  sincronización de Sage y la Lista del recuento toman la marca de la categoría raíz, y el descuento del
  descatalogado va por familia.

## Series Nuevo en el presupuesto (19.0.1.3.0)

- El selector de series (botón de la línea) admite también **Nuevo**, además de 2ª Mano / Ex-Demo
  (Demo sigue sin poder presupuestarse).
- Una serie Nuevo **va a precio de tarifa**: no lleva precio de lote ni es obligatorio; si el lote
  tuviera un `custom_price` suelto, se ignora.
- Nuevo está **condicionado a stock**: el selector solo ofrece series con existencias en ubicación
  interna de la empresa del pedido y `sale.order.line.serial` lo valida.
- Sigue el sistema de reservas existente: la serie queda «Apartada en» ese presupuesto
  (`sale.order.line.serial`; unicidad entre presupuestos/pedidos no cancelados) y, al confirmar, el
  albarán reserva esa serie.

## 2ª Mano solo en paquete (19.0.1.3.0)

- Parámetro `rms_product_state.second_hand_only_in_pack` (Ajustes → Ventas → «2ª Mano solo en paquete»;
  activo por defecto, lo crea la migración/datos; ausente = desactivado). Con él, una serie en estado
  **2ª Mano nunca se presupuesta suelta**: el asistente no la ofrece (muestra el aviso) y
  `sale.order.line.serial` create/write lanza
  «Las unidades de 2ª Mano no se presupuestan sueltas: selecciona un paquete de 2ª Mano.»
  Ex-Demo y Nuevo no se ven afectados.
- **Para el módulo de paquetes (Álvaro)**: crear las series de un paquete con
  `line._rms_add_pack_serials(pack.lot_ids)` o, a mano,
  `env['sale.order.line.serial'].with_context(rms_second_hand_from_pack=True).create(...)`.
  Con ese contexto se salta el bloqueo y **no se exige precio en la caja**: el precio lo pone el reparto
  del paquete. Se siguen validando unicidad y estado.
- El modelo `rms.used.pack` de `rms_stock_delivery_check` (paquetes autorizados, solo para el checklist
  de salida) no se ha tocado.
