# RMS Reservas al presupuestar

Las series (nº de serie) que entran en un presupuesto quedan **reservadas con fecha límite**.

## Reglas
- Plazo por defecto: **1 día laborable** (24 h laborables = misma hora del siguiente día laborable), con el
  calendario de la compañía y sus festivos. Viernes 17:00 → lunes 17:00.
- El comercial amplía hasta **5 días laborables desde el inicio** de la reserva («Ampliar reserva»).
  Por encima, solo un **administrador de ventas** (`sales_team.group_sale_manager`), sin tope.
- Al caducar: actividad «Reserva caducada» al comercial y **2 h laborables de gracia**; pasada la gracia
  se **liberan las unidades** y el presupuesto sigue vivo («Reservar de nuevo» si siguen libres).
- Confirmar el pedido → la reserva pasa a «Confirmada» y deja de contar al entregarse del todo.
- Duración, máximo y gracia: Ajustes › Ventas › «RMS reservas».
- Los presupuestos abiertos al instalar el módulo **no reservan** (solo series creadas/modificadas después).
- «Nuevo condicionado a stock» reserva solo las series concretas elegidas (sin reserva por cantidad).

## Visibilidad
Ventas › Pedidos › **Equipos reservados**: serie, producto, comercial, presupuesto y hasta cuándo (nunca el
cliente). Existencias: columnas «Presupuesto apartado» y «Hasta». Ficha del nº de serie: aviso de reserva.
Un administrador de ventas puede **Liberar** una reserva a mano.

## API para paquetes (contrato)
Una unidad está ocupada si y solo si `stock.lot._rms_is_held()` es True. Los paquetes no guardan su propio
estado por unidad: lo leen de aquí.
- `stock.lot.rms_held` (Boolean con `search`): `[('line_ids.lot_id.rms_held', '=', False)]`.
- `stock.lot._rms_is_held()` → `{lot_id: bool}`; `stock.lot._rms_holding_info()` →
  `{lot_id: {'order_name', 'user_id', 'deadline', 'state'}}` (sin cliente).
- Eventos (métodos vacíos para heredar con `super()`): `sale.order._rms_on_reservation_started(lots)` y
  `_rms_on_reservation_released(lots)`.
- Meter un paquete en un presupuesto = crear sus `sale.order.line.serial`
  (`line._rms_add_pack_serials(pack.lot_ids)`): el temporizador y la unicidad aplican solos.
- Heredar `_action_confirm` / `_action_cancel` siempre con `super()`; «Vendido» se deriva (series entregadas).
- Gancho único de «reserva viva»: `sale.order.line.serial._rms_holding_domain()`.
