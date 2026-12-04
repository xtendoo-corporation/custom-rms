"""RMS · tarea 6 de Sandra: listado de albaranes/pedidos PENDIENTES DE FACTURAR, exportable. IDEMPOTENTE, solo configuración/datos.

Odoo 19 ya trae el listado: Ventas › Para facturar › «Pedidos a facturar» (sale.action_orders_to_invoice, invoice_status='to invoice').
Lo que impide a Sandra exportarlo en producción es no tener `base.group_allow_export` (Exportar), y sin él tampoco puede leer las
plantillas de exportación (ir.exports solo es accesible a ese grupo). Este script:
  1. añade «Permitir exportar» (base.group_allow_export) a los usuarios indicados;
  2. (STOCK=1, opcional) añade Inventario/Usuario (stock.group_stock_user) para ver Inventario › Traslados;
  3. crea la plantilla de exportación compartida «Excel sin facturar lunes» (sale.order) si no existe;
  4. crea el filtro guardado compartido «Entregas pendientes de facturar» en stock.picking.

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK):
    [APPLY=1] [USERS=a@x,b@y] [STOCK=1] odoo shell -d <bd> --no-http < aplicar.py
    REVERT=1 [APPLY=1] odoo shell -d <bd> --no-http < aplicar.py     # deshace SOLO lo que añadió este script
Por defecto USERS=sandra@rmsproaudio.com. La reversión usa los parámetros del sistema rms_albaranes.* donde se anota qué se añadió.
"""
import os

APPLY = bool(os.environ.get('APPLY'))
REVERT = bool(os.environ.get('REVERT'))
STOCK = bool(os.environ.get('STOCK'))
LOGINS = [x.strip() for x in os.environ.get('USERS', 'sandra@rmsproaudio.com').split(',') if x.strip()]
EXPORT_NAME = 'Excel sin facturar lunes'
EXPORT_FIELDS = ['name', 'date_order', 'partner_id', 'user_id', 'company_id', 'amount_total', 'invoice_status',
                 'order_line/product_id', 'order_line/name', 'order_line/product_uom_qty']
FILTER_NAME = 'Entregas pendientes de facturar'
FILTER_DOMAIN = "[('state', '=', 'done'), ('picking_type_code', '=', 'outgoing'), ('sale_id.invoice_status', '=', 'to invoice')]"
PARAM_PREFIX = 'rms_albaranes.'


def log(msg):
    print('## ' + msg)


ICP = env['ir.config_parameter'].sudo()
G_EXPORT = env.ref('base.group_allow_export')
G_STOCK = env.ref('stock.group_stock_user')


def noted(key):
    return [int(x) for x in (ICP.get_param(PARAM_PREFIX + key) or '').split(',') if x]


def note(key, ids):
    ICP.set_param(PARAM_PREFIX + key, ','.join(str(i) for i in sorted(set(ids))))


users = env['res.users'].with_context(active_test=False).search([('login', 'in', LOGINS)])
for missing in set(LOGINS) - set(users.mapped('login')):
    log('AVISO usuario no encontrado: %s' % missing)

if not REVERT:
    for grp, key, wanted in ((G_EXPORT, 'export_uids', True), (G_STOCK, 'stock_uids', STOCK)):
        if not wanted:
            continue
        added = noted(key)
        for u in users:
            if u.has_group(grp.get_external_id()[grp.id]):
                log('%s ya tiene «%s»: sin cambios' % (u.login, grp.name))
                continue
            u.write({'group_ids': [(4, grp.id)]})
            added.append(u.id)
            log('%s: AÑADIDO «%s»' % (u.login, grp.name))
        note(key, added)
    if not env['ir.exports'].sudo().search([('name', '=', EXPORT_NAME), ('resource', '=', 'sale.order')]):
        env['ir.exports'].sudo().create({'name': EXPORT_NAME, 'resource': 'sale.order',
                                         'export_fields': [(0, 0, {'name': f}) for f in EXPORT_FIELDS]})
        ICP.set_param(PARAM_PREFIX + 'export_template', '1')
        log('CREADA plantilla de exportación «%s» (%d campos)' % (EXPORT_NAME, len(EXPORT_FIELDS)))
    else:
        log('plantilla «%s» ya existe: sin cambios' % EXPORT_NAME)
    model = env['ir.model']._get('stock.picking')
    if not env['ir.filters'].sudo().search([('name', '=', FILTER_NAME), ('model_id', '=', 'stock.picking')]):
        env['ir.filters'].sudo().create({'name': FILTER_NAME, 'model_id': 'stock.picking', 'domain': FILTER_DOMAIN,
                                         'context': '{}', 'user_ids': [(5, 0, 0)]})
        ICP.set_param(PARAM_PREFIX + 'filter', '1')
        log('CREADO filtro compartido «%s» en Traslados' % FILTER_NAME)
    else:
        log('filtro «%s» ya existe: sin cambios' % FILTER_NAME)
else:
    for grp, key in ((G_EXPORT, 'export_uids'), (G_STOCK, 'stock_uids')):
        ids = noted(key)
        for u in env['res.users'].with_context(active_test=False).browse(ids).exists():
            u.write({'group_ids': [(3, grp.id)]})
            log('%s: QUITADO «%s» (lo había añadido este script)' % (u.login, grp.name))
        note(key, [])
    if ICP.get_param(PARAM_PREFIX + 'export_template'):
        env['ir.exports'].sudo().search([('name', '=', EXPORT_NAME), ('resource', '=', 'sale.order')]).unlink()
        log('BORRADA plantilla «%s»' % EXPORT_NAME)
    if ICP.get_param(PARAM_PREFIX + 'filter'):
        env['ir.filters'].sudo().search([('name', '=', FILTER_NAME), ('model_id', '=', 'stock.picking')]).unlink()
        log('BORRADO filtro «%s»' % FILTER_NAME)
    for k in ('export_template', 'filter'):
        ICP.set_param(PARAM_PREFIX + k, False)

if APPLY:
    env.cr.commit()
    log('APLICADO (commit)')
else:
    env.cr.rollback()
    log('SIMULACIÓN: rollback, nada guardado')
