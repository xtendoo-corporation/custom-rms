# rms_tesoreria (utilidades locales)

Utilidades para ejecutar scripts de tesorería/cierre en `odoo shell` del contenedor local
(`DB=<copia> ./run.sh script.py [VAR=valor]`), con una librería común (`_lib.py`: usuario de prueba,
helpers de cuentas, terceros, tipos de cambio y facturas). **Solo local, nunca producción.**

Los ensayos de tesorería y cierre (N43, pagarés, póliza USD, caja, VISA, bloqueos, cierre de ejercicio,
variación de existencias) crean datos de ejemplo en la copia y NO se incluyen aquí.
