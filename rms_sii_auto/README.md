# rms_sii_auto

Envío automático al SII y estado visible (ventas, compras y DUA).

El envío lo hace el cron estándar del módulo OCA `l10n_es_aeat_sii_oca`
(«Send Invoices to SII», cada 5 min): **no usa queue_job**. Este módulo añade:

- `rms_sii_status` (Estado SII) en factura y listados: No enviada / En cola /
  Error de envío / Enviada / Aceptada con errores / Enviada con cambios
  pendientes / Anulada. `rms_sii_sent_date`: última respuesta de la AEAT.
- Filtros `SII: pendientes / no enviadas / en cola / con error / enviadas` y
  agrupación «Estado SII»; aviso rojo/amarillo en el formulario.
- Menú Contabilidad > Contabilidad > «SII: pendientes de enviar».
- Cron «RMS SII: programar facturas pendientes» (cada hora): programa las
  contabilizadas y no enviadas (backlog anterior al paso a automático), de
  ventas y compras a la vez, solo en compañías con método «Automático». No
  reintenta las que fallaron (se corrigen y se reenvían a mano).

## Activar (por compañía)
Ajustes > Contabilidad > SII: Método = **Automático**; Modo de envío =
«Con retraso» (p. ej. 1 h) o «Al validar». Hasta que una compañía no pasa a
Automático, el módulo no programa ni envía nada.
