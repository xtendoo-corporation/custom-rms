# D1 · Analítica: solo en compras, nunca en ventas; todas las cuentas de los grupos 6 y 7 pueden llevarla.
# Se configura la APLICABILIDAD del plan analítico (account.analytic.applicability). Sin reglas de reparto (distribution models).
# Las 15 cuentas analíticas de Sage se crean nuevas (code 1..15, compartidas, plan 'Project'); ver más abajo.
plans = env['account.analytic.plan'].search([('parent_id', '=', False)])
rep['plans'] = plans.mapped('name')
# (dominio, prefijos de cuenta, aplicabilidad)
RULES = [
    ('bill', '6,7', 'optional'),             # facturas de proveedor: cuentas 6 y 7 pueden llevar analítica
    ('general', '6,7', 'optional'),          # asientos manuales/gastos: igual en 6 y 7
    ('purchase_order', False, 'optional'),   # pedidos de compra
    ('invoice', False, 'unavailable'),       # facturas de cliente: nunca
    ('sale_order', False, 'unavailable'),    # pedidos de venta: nunca
]
rep['rules'] = {'created': [], 'updated': [], 'unchanged': []}
A = env['account.analytic.applicability']
rep['plans_default'] = {}
for plan in plans:
    if plan.default_applicability != 'unavailable':
        rep['plans_default'][plan.name] = '%s -> unavailable' % plan.default_applicability
        plan.default_applicability = 'unavailable'
    for dom, pref, app in RULES:
        key = 'analytic_rule_%d_%s' % (plan.id, dom + ('_' + pref.replace(',', '') if pref else ''))
        rule = xid_get(key, 'account.analytic.applicability')
        vals = {'analytic_plan_id': plan.id, 'business_domain': dom, 'account_prefix': pref or False,
                'applicability': app, 'company_id': False}
        if not rule:
            rule = A.search([('analytic_plan_id', '=', plan.id), ('business_domain', '=', dom),
                             ('account_prefix', '=', pref or False), ('company_id', '=', False)], limit=1)
            if rule:
                xid_set(key, rule)
        if not rule:
            rule = A.create(vals); xid_set(key, rule); rep['rules']['created'].append(key)
        elif (rule.applicability, rule.business_domain, rule.account_prefix or False, rule.company_id.id or False) != (app, dom, pref or False, False):
            rule.write(vals); rep['rules']['updated'].append(key)
        else:
            rep['rules']['unchanged'].append(key)
rep['distribution_models'] = env['account.analytic.distribution.model'].search_count([])
# --- comprobación con cuentas reales (6xx/7xx/otras) y dominios
accs = env['account.account']
def sample(prefix):
    return accs.search([('code', '=like', prefix + '%')], limit=1)
chk = {}
for dom in ('bill', 'invoice', 'general', 'purchase_order', 'sale_order'):
    for pref in ('6', '7', '2'):
        a = sample(pref)
        chk['%s/%sxx' % (dom, pref)] = plans[:1]._get_applicability(business_domain=dom, account=a.id, company_id=1) if a else 'sin cuenta'
rep['aplicabilidad_efectiva'] = chk
# cuentas 6/7 en total por compañía (cualquier cuenta 6xx/7xx queda cubierta por prefijo)
rep['cuentas_6_7'] = {'grupo6': accs.search_count([('code', '=like', '6%')]), 'grupo7': accs.search_count([('code', '=like', '7%')])}
# --- las 15 cuentas analíticas de Sage (Niveles analiticos.xlsx): TODAS nuevas, compartidas (sin compañía), en el plan existente
# 'Project', con code = nº de nivel Sage. Idempotente por code+nombre (+xmlid). No se toca, renombra ni archiva ninguna existente
# (hay nombres parecidos —Escuela Cursos, Equipo DEMO, Sala Inn— que NO se reutilizan).
ws = sheet('Niveles analiticos.xlsx')
sage = [(str(int(r[0])), str(r[1]).strip()) for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None and r[1]]
proj_plan = env['account.analytic.plan'].search([('name', '=', 'Project'), ('parent_id', '=', False)], limit=1)
assert proj_plan, "no existe el plan analítico 'Project'"
AA = env['account.analytic.account'].with_context(active_test=False)
before = set(AA.search([]).ids)
rep['sage_analiticas'] = {'plan': proj_plan.name, 'origen': len(sage), 'creadas': [], 'sin_cambios': [], 'descartadas': []}
for code, name in sage:
    key = 'analytic_sage_%s' % code
    acc = xid_get(key, 'account.analytic.account')
    if not acc:
        acc = AA.search([('code', '=', code), ('name', '=', name), ('plan_id', '=', proj_plan.id), ('company_id', '=', False)], limit=1)
        if acc:
            xid_set(key, acc)
    if acc:
        rep['sage_analiticas']['sin_cambios'].append(code)
        continue
    acc = AA.create({'name': name, 'code': code, 'plan_id': proj_plan.id, 'company_id': False})
    xid_set(key, acc)
    rep['sage_analiticas']['creadas'].append('%s %s' % (code, name))
rep['sage_analiticas']['existentes_intactas'] = len(before)
rep['sage_analiticas']['total_con_xmlid_sage'] = IMD.search_count([('module', '=', MOD), ('name', '=like', 'analytic\\_sage\\_%')])
finish()
