# Rollback del depósito de venta. SIMULACIÓN por defecto (sin APPLY=1 hace rollback). NO borra nada que tenga movimientos:
# lo que tiene historial se ARCHIVA; lo vacío se elimina. No toca stock ni facturas.
# Uso: APPLY=1 [PERMISOS=login1,login2] odoo shell -d <bd> < rollback.py
#   PERMISOS (opcional): logins a los que se quita stock.group_adv_location (solo si no lo tenían antes de este proyecto).
import os
APPLY = bool(os.environ.get('APPLY'))
env = env(user=1)
acciones = 0
Route = env['stock.route'].with_context(active_test=False)
for route in Route.search([('rms_deposit_partner_id', '!=', False)]):
    usada = env['sale.order.line'].search_count([('route_ids', 'in', route.id)]) or env['stock.move'].search_count([('rule_id', 'in', route.rule_ids.ids)])
    if usada:
        route.write({'active': False, 'sale_selectable': False}); route.rule_ids.write({'active': False})
        print('ARCHIVADA ruta %s (%s) con historial' % (route.name, route.company_id.name))
    else:
        nombre = route.name; route.rule_ids.unlink(); route.unlink(); print('ELIMINADA ruta vacía %s' % nombre)
    acciones += 1
Loc = env['stock.location'].with_context(active_test=False)
for loc in Loc.search([('location_id.rms_customer_deposit', '=', True)]):
    con_stock = env['stock.quant'].search_count([('location_id', '=', loc.id), ('quantity', '!=', 0)])
    con_historial = env['stock.move.line'].search_count(['|', ('location_id', '=', loc.id), ('location_dest_id', '=', loc.id)])
    if con_stock:
        print('NO SE TOCA %s: aún tiene stock del cliente' % loc.complete_name)
        continue
    if con_historial:
        loc.write({'active': False}); print('ARCHIVADA ubicación %s' % loc.complete_name)
    else:
        nombre = loc.complete_name; loc.unlink(); print('ELIMINADA ubicación vacía %s' % nombre)
    acciones += 1
Type = env['stock.picking.type'].with_context(active_test=False)
for ptype in Type.search([('rms_deposit_kind', '!=', False)]):
    if env['stock.picking'].search_count([('picking_type_id', '=', ptype.id)]):
        ptype.write({'active': False}); print('ARCHIVADO tipo %s (%s)' % (ptype.sequence_code, ptype.company_id.name))
    else:
        codigo = ptype.sequence_code; ptype.unlink(); print('ELIMINADO tipo vacío %s' % codigo)
    acciones += 1
for login in [x.strip() for x in os.environ.get('PERMISOS', '').split(',') if x.strip()]:
    user = env['res.users'].search([('login', '=', login)])
    if user:
        user.write({'group_ids': [(3, env.ref('stock.group_adv_location').id)]}); acciones += 1; print('QUITADO permiso a %s' % login)
print('INFO el código (rms_stock_delivery_check) no se desinstala: queda el módulo de checklist; el tipo «Venta desde depósito» creado a mano en pruebas no existe en prod.')
print('RESUMEN acciones=%d modo=%s' % (acciones, 'APPLY' if APPLY else 'SIMULACION'))
if APPLY:
    env.cr.commit()
else:
    env.cr.rollback()
