"""Verifica #27 (P&G por analítica) y #28 (mayor por analítica) con datos de prueba y ROLLBACK (no deja nada).
Ejecutar DESPUÉS de aplicar.py:   odoo shell -d <bd> --no-http < verificar.py
Usuario: María Carballar (permisos reales, sin tocar).
"""
res = []


def check(name, ok, info=''):
    ok = bool(ok)
    res.append(ok)
    print('%s %s %s' % ('OK  ' if ok else 'FALLO', name, info))


maria = env['res.users'].search([('login', 'ilike', 'carballar')], limit=1)
env = env(context=dict(env.context, allowed_company_ids=[1], lang='es_ES'))
envM = env(user=maria.id)
AA = env['account.analytic.account']
A = AA.search([('name', '=', 'FORM-Venta de equipos')], limit=1)
B = AA.search([('name', '=', 'FORM-Feria')], limit=1)
S = AA.search([('name', '=', 'FORM-Cursos')], limit=1) or AA.search([('code', '!=', False)], limit=1, order='id desc')
check('analíticas de prueba existentes', A and B and S, '%s, %s, %s' % (A.name, B.name, S.name))
acc = lambda code: env['account.account'].search([('code', '=', code)], limit=1)
partner = env['res.partner'].search([('customer_rank', '>', 0)], limit=1)
supplier = env['res.partner'].search([('supplier_rank', '>', 0)], limit=1)

inst = envM['mis.report.instance'].search([('name', 'like', 'filtrable por analítica')], limit=1)
check('#27 existe la instancia MIS y María la puede leer', inst, inst.name)


def mis(dom):
    """Valores de la 1.ª columna (año actual) por etiqueta de fila, con el filtro analítico que pone la barra del widget."""
    r = inst.with_context(mis_analytic_domain=dom).compute()
    out = {}
    for row in r['body']:
        c = row['cells'][0]
        if isinstance(c.get('val'), (int, float)) and c['val']:
            out[row['label'].strip()] = c['val']
    return out


def sales(v):
    return sum(x for k, x in v.items() if k.startswith('1. Importe neto'))


def gastos(v):
    return sum(x for k, x in v.items() if k.startswith('7. Otros gastos'))


import datetime
year = datetime.date.today().year
base_all, base_A, base_B = mis([]), mis([('analytic_distribution', 'in', [A.id])]), mis([('analytic_distribution', 'in', [B.id])])

# datos de prueba (rollback): venta 100 % A (1000), gasto 100 % B (400), venta repartida 50/50 A-B (600)
d = datetime.date(year, 6, 15).isoformat()
inv = env['account.move'].create({'move_type': 'out_invoice', 'partner_id': partner.id, 'invoice_date': d, 'invoice_line_ids': [
    (0, 0, {'name': 'V-A 100%', 'account_id': acc('700000000').id, 'price_unit': 1000, 'quantity': 1, 'tax_ids': False,
            'analytic_distribution': {str(A.id): 100}}),
    (0, 0, {'name': 'V-AB 50/50', 'account_id': acc('700000000').id, 'price_unit': 600, 'quantity': 1, 'tax_ids': False,
            'analytic_distribution': {str(A.id): 50, str(B.id): 50}}),
    (0, 0, {'name': 'V-sin analítica', 'account_id': acc('700000000').id, 'price_unit': 70, 'quantity': 1, 'tax_ids': False})]})
inv.action_post()
bill = env['account.move'].create({'move_type': 'in_invoice', 'partner_id': supplier.id, 'invoice_date': d, 'ref': 'TEST-INFORMES', 'invoice_line_ids': [
    (0, 0, {'name': 'G-B 100%', 'account_id': acc('629000030').id, 'price_unit': 400, 'quantity': 1, 'tax_ids': False,
            'analytic_distribution': {str(B.id): 100}})]})
bill.action_post()
env.flush_all()
new_all, new_A, new_B = mis([]), mis([('analytic_distribution', 'in', [A.id])]), mis([('analytic_distribution', 'in', [B.id])])

# ---- #27 P&G por analítica (MIS Builder) ----
check('#27 sin filtro: ingresos +1670 y gastos -400 respecto a antes',
      abs(sales(new_all) - sales(base_all) - 1670) < .01 and abs(gastos(new_all) - gastos(base_all) + 400) < .01,
      '%s / %s' % (sales(new_all) - sales(base_all), gastos(new_all) - gastos(base_all)))
check('#27 filtrando analítica B (100 %): gasto -400 exacto', abs(gastos(new_B) - gastos(base_B) + 400) < .01,
      gastos(new_B) - gastos(base_B))
check('#27 filtrando analítica A: ingresos +1600 (1000 + línea 50/50 contada ENTERA)',
      abs(sales(new_A) - sales(base_A) - 1600) < .01, sales(new_A) - sales(base_A))
# LIMITACIÓN: MIS filtra apuntes (no líneas analíticas): una línea repartida cuenta entera en cada analítica.
ana = env['account.analytic.line'].read_group([('move_line_id', 'in', inv.line_ids.ids)], ['amount:sum'], ['account_id'])
ana = {g['account_id'][0]: g['amount'] for g in ana}
check('#27 LIMITACIÓN conocida: lo analítico real (50/50) A=1300 B=300 ≠ lo que suma el filtro MIS (A=1600 B=600)',
      abs(ana[A.id] - 1300) < .01 and abs(ana[B.id] - 300) < .01, ana)

# ---- #28 Mayor por analítica (account_financial_report) ----
def gl(user_env, ccs):
    w = user_env['general.ledger.report.wizard'].create({
        'date_from': '%d-01-01' % year, 'date_to': '%d-12-31' % year, 'company_id': 1, 'target_move': 'posted',
        'cost_center_ids': [(6, 0, ccs)] if ccs else False, 'show_cost_center': True, 'centralize': False,
        'hide_account_at_0': False})
    vals = user_env['report.account_financial_report.general_ledger']._get_report_values(w, w._prepare_report_data())
    return [(a['code'], l['entry'], l['debit'], l['credit']) for a in vals['general_ledger'] for l in a.get('move_lines', [])]


check('#28 el asistente «Libro mayor» tiene el filtro «Centros de coste»',
      'cost_center_ids' in env['general.ledger.report.wizard']._fields
      and env['general.ledger.report.wizard']._fields['cost_center_ids'].comodel_name == 'account.analytic.account')
allm = gl(envM, [])
mA = gl(envM, [A.id])
mB = gl(envM, [B.id])
mAB = gl(envM, [A.id, B.id])
check('#28 mayor sin filtro incluye los dos asientos de prueba', all(any(e[1] == m.name for e in allm) for m in (inv, bill)))
check('#28 mayor analítica A: solo apuntes de A (700: 1000 + 600)', sorted(x[3] for x in mA if x[1] == inv.name) == [600.0, 1000.0], [x for x in mA if x[1] == inv.name])
check('#28 mayor analítica B: apunte 600 (50/50) y gasto 400', sorted(x[3] or x[2] for x in mB if x[1] in (inv.name, bill.name)) == [400.0, 600.0])
check('#28 mayor A+B no incluye la línea sin analítica (70)', not any(x[3] == 70.0 and x[1] == inv.name for x in mAB))
check('#28 mayor sin filtro SÍ incluye la línea sin analítica (70)', any(x[3] == 70.0 and x[1] == inv.name for x in allm))
check('#28 María lo ejecuta con sus permisos actuales', len(mA) > 0)
print('RESULTADO: %s (%d/%d)' % ('TODO OK' if all(res) else 'HAY FALLOS', sum(res), len(res)))
env.cr.rollback()
