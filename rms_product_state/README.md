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
