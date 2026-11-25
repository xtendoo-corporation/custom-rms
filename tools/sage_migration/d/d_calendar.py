# D3 · Calendario fiscal-contable -> proyecto "Calendario fiscal-contable" por sociedad con tareas recurrentes (project).
# Sin asignados, privacidad solo seguidores (único seguidor: dani@rmsproaudio.com), sin correo. 'X' en el Excel = no aplica (a confirmar). Los plazos legales exactos no vienen en el
# fichero: date_deadline = primer día del periodo indicado (orientativo, a confirmar con la asesoría).
import datetime as dt
ws = sheet('Calendario procesos fiscal contable.xlsx')
data = [r[:5] for r in ws.iter_rows(min_row=3, values_only=True) if r[0]]
COLS = {'RMS': 1, 'ET': 2, 'RJB': 3}            # columnas B,C,D -> id de compañía; E 'Resto' -> 4..8
CIAS = {1: 1, 2: 2, 3: 3}
for c in env["res.company"].search([("id", ">", 3)]).ids:   # ids reales (no siempre 4..8 si hubo intentos previos)
    CIAS[c] = 4
START = dt.date(2027, 1, 4)                      # lunes posterior al corte 01/01/2027
def occurrences(proc, freq):
    f = (freq or '').strip().lower()
    if f in ('x', ''):
        return []
    if f == 'diario':       return [('', START, 1, 'day')]
    if f.startswith('lunes'): return [('(lunes)', START, 1, 'week'), ('(miércoles)', START + dt.timedelta(days=2), 1, 'week')]
    if f == 'mensual':     return [('', dt.date(2027, 2, 1), 1, 'month')]
    if f == 'trimestral':  return [('', dt.date(2027, 4, 1), 3, 'month')]
    if f == 'anual':
        return [('', dt.date(2028, 1, 1) if 'cierre' in proc.lower() else dt.date(2027, 7, 1), 1, 'year')]
    if 'abril' in f:       return [('(abril)', dt.date(2027, 4, 1), 1, 'year'), ('(octubre)', dt.date(2027, 10, 1), 1, 'year'), ('(diciembre)', dt.date(2027, 12, 1), 1, 'year')]
    return None
P, T = env['project.project'], env['project.task']
rep['por_sociedad'] = {}; rep['sin_interpretar'] = []
for cid, col in CIAS.items():
    comp = env['res.company'].browse(cid)
    pk = 'proj_calfiscal_%d' % cid
    proj = xid_get(pk, 'project.project')
    if not proj:
        proj = P.create({'name': 'Calendario fiscal-contable', 'company_id': cid, 'allow_recurring_tasks': True,
                         'privacy_visibility': 'followers', 'user_id': False, 'partner_id': False,
                         'description': 'Procesos periódicos fiscal-contables de %s (origen: Sage, Calendario procesos fiscal contable.xlsx). Fechas orientativas.' % comp.name})
        xid_set(pk, proj); rep['por_sociedad'].setdefault(cid, {'proyecto': 'creado', 'tareas': 0, 'unchanged': 0})
    else:
        rep['por_sociedad'].setdefault(cid, {'proyecto': 'existente', 'tareas': 0, 'unchanged': 0})
    # Visibilidad: solo invitados/seguidores (no pisa los proyectos de RMS ni se ve en toda la compañía).
    # Único seguidor: el usuario de implantación (LOGIN_SEGUIDOR); el resto de accesos los decide el cliente.
    if proj.privacy_visibility != 'followers':
        proj.privacy_visibility = 'followers'; rep['por_sociedad'][cid]['proyecto'] += ' (visibilidad corregida)'
    seg = env['res.users'].search([('login', '=', os.environ.get('LOGIN_SEGUIDOR', 'dani@rmsproaudio.com'))], limit=1)
    if seg and seg.partner_id not in proj.message_partner_ids:
        proj.message_subscribe(partner_ids=seg.partner_id.ids)
    colidx = col if cid <= 3 else 4
    for r in data:
        occ = occurrences(r[0], r[colidx])
        if occ is None:
            rep['sin_interpretar'].append((r[0], r[colidx])); continue
        for suf, d0, n, unit in occ:
            tk = 'task_calfiscal_%d_%s%s' % (cid, re.sub(r'\W+', '_', norm(r[0])), re.sub(r'\W+', '', suf))
            t = xid_get(tk, 'project.task')
            if t:
                rep['por_sociedad'][cid]['unchanged'] += 1; continue
            t = T.create({'name': ('%s %s' % (r[0], suf)).strip(), 'project_id': proj.id, 'company_id': cid, 'user_ids': [(6, 0, [])],
                          'date_deadline': d0, 'recurring_task': True, 'repeat_interval': n, 'repeat_unit': unit, 'repeat_type': 'forever',
                          'description': 'Frecuencia en Sage: %s. Fecha de partida orientativa.' % r[colidx]})
            xid_set(tk, t); rep['por_sociedad'][cid]['tareas'] += 1
finish()
