# D2 · Usuarios.xlsx (17). No se crean los que ya existen (casación por nombre). Sin correo ni invitaciones.
# Los inexistentes se crearían con permisos mínimos (solo usuario interno) y acceso solo a las sociedades indicadas;
# el fichero no trae correo, por lo que NO se inventa login: se listan como pendientes.
ALIAS = {'maria jose sivianes': 'pepa sivianes', 'alicia alvarez molina': 'alicia molina',
         'pablo garcia fernandez': 'pablo garcia', 'alvaro jimenez': 'alvaro jimenez', 'alonso partal villa': 'alonso partal',
         'vicente perez cejas': 'vicente perez', 'mateu coll morey': 'mateu coll', 'alicia martin espinosa': 'alicia martin',
         'miguel angel jimenez': 'miguel angel jimenez'}
ws = sheet('Usuarios.xlsx')
rows = [r[:3] for r in ws.iter_rows(min_row=3, values_only=True) if r[0] and norm(r[0]) not in ('nombre', 'usuarios')]
U = env['res.users'].with_context(active_test=False)
users = {}
for u in U.search([('share', '=', False)]):
    users.setdefault(norm(u.name), []).append(u)
interesting = ['base.group_system', 'account.group_account_manager', 'account.group_account_user', 'account.group_account_invoice',
               'sales_team.group_sale_manager', 'sales_team.group_sale_salesman_all_leads', 'sales_team.group_sale_salesman',
               'purchase.group_purchase_manager', 'purchase.group_purchase_user', 'stock.group_stock_manager', 'stock.group_stock_user']
rep['usuarios'] = []; rep['creados'] = []; rep['pendientes_crear'] = []
for name, dept, oper in rows:
    k = ALIAS.get(norm(name), norm(name))
    cand = users.get(k) or []
    if not cand:  # casación por nombre+apellido
        t = k.split()
        cand = [u for key, us in users.items() for u in us if t and key.split()[0] == t[0] and key.split()[-1] == t[-1]]
    if len(cand) == 1:
        u = cand[0]
        rep['usuarios'].append({'sage': name, 'operativa': oper, 'odoo_id': u.id, 'activo': u.active,
            'companias': u.company_ids.ids, 'grupos_clave': [g for g in interesting if u.has_group(g)] if u.active else [],
            'accion': 'existe: no se crea ni se modifica'})
    else:
        rep['pendientes_crear'].append({'sage': name, 'operativa': oper, 'candidatos': [c.id for c in cand],
            'motivo': 'no existe o ambiguo; sin correo en el fichero no se crea'})
rep['resumen'] = {'total': len(rows), 'existentes': len(rep['usuarios']), 'creados': 0, 'pendientes': len(rep['pendientes_crear']),
                  'a_definir': [r[0] for r in rows if (r[2] or '').strip().lower() == 'a definir']}
finish()
