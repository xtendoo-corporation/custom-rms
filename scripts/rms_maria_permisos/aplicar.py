# Idempotente. María Carballar (m.carballar@rmsproaudio.com): + Inventario/Usuario + «Logística - Acceso Inventario».
# + «RMS - Consulta de configuración» (módulo rms_config_consulta: menús Ajustes/Facturación›Configuración, solo vista)
# + seguidora de los proyectos «Calendario fiscal-contable» (visibilidad por seguidores).
# + Inventario › Informes (stock.menu_warehouse_report, hoy solo Inventario/Administrador): se le AÑADE a ese menú el grupo
#   «RMS - Consulta de configuración» (solo visibilidad; las ACL de lectura de stock_user ya bastan para abrir sus 3 hijos).
# stock.lot: crear/modificar sí, borrar no -> módulo rms_stock_lot_no_unlink (no es de este script).
# NO se da stock_manager ni administración. Sin APPLY=1 hace rollback (simulación).
import os
LOGIN = 'm.carballar@rmsproaudio.com'
ADD = ['stock.group_stock_user', 'custom.logistica_inventario', 'rms_config_consulta.group_rms_config_consulta']
u = env['res.users'].search([('login', '=', LOGIN)])
assert len(u) == 1, 'usuario no encontrado'
cambios = 0
for xid in ADD:
    g = env.ref(xid, raise_if_not_found=False)
    if not g:
        print('INFO falta el grupo %s (instalar antes el módulo rms_config_consulta); se omite' % xid)
        continue
    if g in u.group_ids:
        print('SIN CAMBIOS ya tiene', xid)
    else:
        u.write({'group_ids': [(4, g.id)]}); cambios += 1
        print('CAMBIO añadido', xid)
# Inventario › Informes: visibilidad del menú padre para el grupo de consulta (no da ACL; aditivo, no quita Inventario/Administrador)
gc = env.ref('rms_config_consulta.group_rms_config_consulta', raise_if_not_found=False)
mn = env.ref('stock.menu_warehouse_report')
if gc:
    if gc in mn.group_ids:
        print('SIN CAMBIOS menú Inventario › Informes ya visible para', gc.full_name)
    else:
        mn.write({'group_ids': [(4, gc.id)]}); cambios += 1
        print('CAMBIO menú Inventario › Informes: añadido grupo', gc.full_name)
# Seguidora de los proyectos «Calendario fiscal-contable» (todas las compañías, activos y archivados)
proy = env['project.project'].sudo().with_context(active_test=False).search([('name', 'ilike', 'Calendario fiscal')])
for pr in proy:
    if u.partner_id in pr.message_partner_ids:
        print('SIN CAMBIOS ya sigue proyecto %s (%s)' % (pr.id, pr.name))
    else:
        pr.message_subscribe(partner_ids=u.partner_id.ids); cambios += 1
        print('CAMBIO seguidora de proyecto %s (%s)' % (pr.id, pr.name))
print('INFO proyectos calendario fiscal: %d' % len(proy))
print('RESUMEN cambios=%d modo=%s' % (cambios, 'APPLY' if os.environ.get('APPLY') else 'SIMULACION'))
if os.environ.get('APPLY'):
    env.cr.commit()
else:
    env.cr.rollback()
