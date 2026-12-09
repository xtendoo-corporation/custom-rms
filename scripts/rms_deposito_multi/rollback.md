# Rollback · depósito de venta RMS (no ejecutar sin orden expresa)

Orden: 1) comprobar que no hay stock de clientes en depósito sin resolver · 2) `rollback.py` en simulación y revisar ·
3) `APPLY=1` · 4) desinstalar el módulo en el despliegue (opcional).

1. **Nada en casa de clientes**: Inventario › Depósitos en clientes › «Qué hay en casa de los clientes» debe estar vacío
   (o decidir antes: vender, devolver o regularizar). El script NO toca stock.
2. `./run.sh rollback <contenedor> <bd>` → simulación (hace rollback). Revisar el listado: lo vacío se elimina,
   lo que tiene historial se archiva (rutas y reglas, ubicaciones de cliente, tipos DEP/ENV-VUE-VTA).
3. `APPLY=1 ./run.sh rollback <contenedor> <bd>`. Con `PERMISOS=login1,login2` quita `stock.group_adv_location`
   (solo a quien no lo tuviera antes; Sandra y logística lo reciben con `permisos_deposito.py`).
4. Los albaranes ya validados con DEP/* conservan su nombre y movimientos (el tipo archivado sigue ahí).
   La política «según entregado» desaparece al desinstalar el módulo (era solo de las líneas con ruta de depósito;
   las políticas de los productos no se han tocado nunca).
5. Si hay que dar marcha atrás del código: desinstalar `rms_stock_deposit_sale`. `rms_stock_delivery_check` solo
   cambia internamente (`_rms_open_units`): sin el módulo nuevo se comporta como antes.
6. Copia de seguridad previa recomendada: dump de la base antes de aplicar (lo hace rms-contabilidad en su despliegue).
