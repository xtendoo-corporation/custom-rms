# RMS Receivable Forecast

## Qué hace

Añade el informe **Previsión de cobros**, que reúne en una sola lista todo lo que los
clientes tienen pendiente con la empresa y lo que la empresa les debe a ellos:

- facturas pendientes de cobro, enteras o en parte;
- cobros recibidos en el banco que todavía no se han aplicado a ninguna factura
  (anticipos);
- abonos que siguen sin compensar;
- importes pendientes en cuentas puente de compensación;
- saldos de apertura y asientos manuales en cuentas de clientes.

Cada línea del informe es un apunte contable validado que sigue sin conciliar. El
importe **Pendiente** es positivo cuando el cliente nos debe y negativo cuando el
cliente tiene saldo a su favor.

## Tipos de partida

El tipo se deduce del documento que originó el apunte:

| Tipo                          | Cuándo aparece                                                                         |
| ----------------------------- | -------------------------------------------------------------------------------------- |
| Factura pendiente de cobro    | Factura o recibo de venta con importe sin cobrar.                                      |
| Abono pendiente               | Factura rectificativa de cliente que no se ha compensado.                              |
| Anticipo sin factura          | Cobro registrado en un diario de banco o caja que no se ha aplicado a ninguna factura. |
| Compensación en cuenta puente | Apunte sin conciliar en una cuenta marcada como cuenta puente.                         |
| Apertura / asiento manual     | Cualquier otro apunte pendiente en una cuenta de clientes.                             |

No aparecen los asientos en borrador ni los cancelados, ni los apuntes que ya están
conciliados del todo.

## Vencimientos

Una partida está **vencida** cuando el cliente debe dinero y su fecha de vencimiento ya
ha pasado. Si el apunte no tiene vencimiento, se usa su fecha contable. Los saldos a
favor del cliente nunca cuentan como vencidos. La columna **Días vencido** indica
cuántos días han pasado desde el vencimiento.

## Configuración

Para que una cuenta aparezca en el informe como cuenta puente:

1. Ir a _Facturación (o Contabilidad) > Configuración > Plan contable_ y abrir la
   cuenta.
2. Marcar **Permitir conciliación**.
3. Marcar **Cuenta puente de compensación**.

La cuenta tiene que permitir conciliación: sin ella no se puede saber qué partidas
siguen abiertas. Odoo no deja guardar una cuenta puente que no la permita.

Las cuentas de clientes (tipo _A cobrar_) aparecen siempre, sin configurar nada.

## Uso

El informe está en _Facturación (o Contabilidad) > Clientes > Previsión de cobros_. Se
abre agrupado por cliente y tiene:

- **vista de lista**, con totales del importe original y del pendiente, y un botón para
  abrir el asiento de cada línea;
- **vista pivote**, con los clientes en filas y los tipos de partida en columnas;
- **filtros** por tipo de partida, vencidas, "Nos deben", "Saldo a favor del cliente" y
  fecha de vencimiento;
- **agrupaciones** por cliente, tipo, empresa y mes de vencimiento.

Las líneas vencidas salen en rojo, los anticipos en azul y las compensaciones en
naranja.

## Permisos

Pueden consultar el informe los usuarios con permiso de facturación o de solo lectura en
contabilidad. Es de solo lectura: no se puede crear, modificar ni borrar nada desde él.
Con varias empresas, cada usuario ve solo las partidas de las empresas que tiene
activas.

## Detalles técnicos

- `receivable.forecast` es una vista SQL (`_auto = False`) sobre `account_move_line`. No
  guarda datos propios, así que siempre refleja el estado actual de la contabilidad.
- Los importes están en la moneda de la empresa. Las facturas en otra moneda se muestran
  convertidas.
- `account.account` recibe el campo `receivable_forecast_bridge`, con una restricción
  que obliga a tener `reconcile` activado.

## Dependencias

Depende solo de `account`.

## Tests

Los tests están en `tests/test_receivable_forecast.py` y cubren los cinco tipos de
partida, las exclusiones (borradores, cancelados y conciliados), los cobros parciales,
los vencimientos, el botón para abrir el asiento, la restricción de la cuenta puente,
los permisos de acceso y la regla multiempresa.

```bash
docker compose run --rm odoo odoo -d test_rms_forecast --test-enable \
    --stop-after-init --workers=0 -i rms_receivable_forecast \
    --test-tags /rms_receivable_forecast
```
