# RMS · Pasar los bienes a «facturar lo entregado»

Script puntual para `odoo shell`. Requiere el módulo `rms_sale_invoicing`
instalado en la base (aplicar.py aborta si no lo está).

Cada script se lanza con `comun.py` delante. Si se pasa un script suelto, se
para antes de tocar nada.

| Script | Escribe | Qué hace |
| --- | --- | --- |
| `simular.py` | No | Base de datos, productos afectados (activos y archivados, por tipo) y pedidos confirmados afectados con su «a facturar» y estado actuales. |
| `aplicar.py` | Sí | Guarda el CSV, pasa los bienes a «delivery» sin mensajes de seguimiento y recalcula los pedidos confirmados. Idempotente. Exige `CONFIRMAR_BD`. |
| `verificar.py` | No | Comprueba que no quedan bienes en «order», que los servicios no han cambiado (con `RUTA_CSV`) y los pedidos conocidos. |
| `revertir.py` | Sí | Devuelve a «order» los bienes del CSV y recalcula los pedidos. Exige `CONFIRMAR_BD` y `RUTA_CSV`. |

## Pedidos facturados por encima de lo entregado

Un pedido facturado por lo pedido y aún sin entregar (o entregado en parte)
quedaría, al recalcularlo con «delivery», «a facturar» en **negativo**: Odoo
propondría un abono. Por eso `aplicar.py` **no recalcula** esos pedidos: los
lista. Se van poniendo bien solos a medida que se entrega. Para recalcularlos
igualmente: `INCLUIR_FACTURADO_DE_MAS=1`.

## Comandos (servidor de RMS, base `rms-pruebas`)

Desde esta carpeta, en el equipo con acceso al servidor (ajustar el contenedor
si no es `rms-odoo-1`):

```bash
BD=rms-pruebas
SSH="ssh ubuntu@<servidor-rms>"
SHELL_ODOO="odoo shell --no-http -d $BD --log-level=error"

# 0. Instalar el módulo (con el código ya desplegado en el servidor)
$SSH "docker exec rms-odoo-1 odoo -d $BD -i rms_sale_invoicing --stop-after-init --no-http"

# 1. Simular (no escribe nada)
cat comun.py simular.py | $SSH "docker exec -i rms-odoo-1 $SHELL_ODOO"

# 2. Aplicar: hay que escribir el nombre de la base
cat comun.py aplicar.py | $SSH "docker exec -i -e CONFIRMAR_BD=rms-pruebas rms-odoo-1 $SHELL_ODOO"

# 3. Verificar (RUTA_CSV: la ruta que imprime aplicar.py)
cat comun.py verificar.py | $SSH "docker exec -i -e RUTA_CSV=<csv> rms-odoo-1 $SHELL_ODOO"
```

El CSV queda dentro del contenedor, en
`/var/lib/odoo/rms_politica_facturacion/`, que está en el volumen de datos de
Odoo. Para guardar una copia fuera:
`docker cp rms-odoo-1:<csv> ~/backups/rms/`.

## Revertir

```bash
cat comun.py revertir.py | $SSH "docker exec -i -e CONFIRMAR_BD=rms-pruebas -e RUTA_CSV=<csv> rms-odoo-1 $SHELL_ODOO"
```

Después, para que los bienes nuevos vuelvan a nacer con «order», desinstalar
`rms_sale_invoicing` (devuelve Ajustes de Ventas a «order»). Hay que revertir
**antes** de desinstalar, porque el recálculo usa un método del módulo.
