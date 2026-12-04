"""RMS · verificación de SOLO LECTURA de la corrección de cuentas (recuento 100 %). Sale con FALLOS: n."""
import json
from collections import Counter
env.cr.execute("SET TRANSACTION READ ONLY")
CR = env.cr
CIAS = (1, 2, 3)
AA = env['account.account'].with_context(active_test=False)
fails = []
COM = ('629000030', '700000000', '310000000')


def code(aid, cid):
    return AA.browse(aid).with_company(cid).code if aid else None


def ok(cond, msg):
    if not cond:
        fails.append(msg)
        print('  FALLO:', msg)


def acc(cid, cd):
    return AA.with_company(cid).search([('code', '=', cd), ('company_ids', 'in', cid)])


print('A. Cuentas necesarias')
for cid in CIAS:
    for cd in ('600000100', '600000200', '600000300', '600000777', '600000999', '600001000', '700001000', '300000000'):
        ok(len(acc(cid, cd).filtered('active')) == 1, 'cía %s falta cuenta %s' % (cid, cd))
print('B. Defectos de compañía y categorías (291)')
Cat = env['product.category']
for cid in CIAS:
    cats = Cat.with_company(cid).search([])
    exp, inc, stk = Counter(), Counter(), Counter()
    for c in cats:
        exp[c.property_account_expense_categ_id.code] += 1
        inc[c.property_account_income_categ_id.code] += 1
        stk[c.property_stock_valuation_account_id.code] += 1
    print('  cía %s categorías %d: gasto %s ingreso %s valoración %s' % (cid, len(cats), dict(exp), dict(inc), dict(stk)))
    ok(dict(exp) == {'600001000': len(cats)}, 'cía %s categorías gasto %s' % (cid, dict(exp)))
    ok(dict(inc) == {'700001000': len(cats)}, 'cía %s categorías ingreso %s' % (cid, dict(inc)))
    ok(dict(stk) == {'300000000': len(cats)}, 'cía %s categorías valoración %s' % (cid, dict(stk)))
print('C. Productos: cuenta efectiva (todas las plantillas, activas e inactivas)')
P = env['product.template'].with_context(active_test=False, lang='es_ES')
for cid in CIAS:
    prods = P.with_company(cid).search(['|', ('company_id', '=', False), ('company_id', '=', cid)])
    CR.execute("SELECT id FROM product_template WHERE property_account_expense_id->>%s IS NOT NULL", (str(cid),))
    own_exp = {r[0] for r in CR.fetchall()}
    CR.execute("SELECT id FROM product_template WHERE property_account_income_id->>%s IS NOT NULL", (str(cid),))
    own_inc = {r[0] for r in CR.fetchall()}
    cnt_e, cnt_i, sin_e, sin_i = Counter(), Counter(), Counter(), Counter()
    for p in prods:
        a = p._get_product_accounts()
        ce = a['expense'].code if a['expense'] else None
        ci = a['income'].code if a['income'] else None
        cnt_e[ce] += 1
        cnt_i[ci] += 1
        if p.id not in own_exp:
            sin_e[ce] += 1
        if p.id not in own_inc:
            sin_i[ci] += 1
    print('  cía %s: %d plantillas; sin cuenta propia de gasto %s; sin cuenta propia de ingreso %s' % (
        cid, len(prods), dict(sin_e), dict(sin_i)))
    ok(set(sin_e) == {'600001000'}, 'cía %s productos sin cuenta propia (gasto) -> %s' % (cid, dict(sin_e)))
    ok(set(sin_i) == {'700001000'}, 'cía %s productos sin cuenta propia (ingreso) -> %s' % (cid, dict(sin_i)))
    ok(not any(c in COM for c in list(cnt_e) + list(cnt_i)), 'cía %s comodín efectivo %s %s' % (cid, dict(cnt_e), dict(cnt_i)))
    print('    gasto efectivo (resumen):', dict(cnt_e.most_common(40)))
print('D. Productos con cuenta propia (gasto): cuenta por compañía')
CR.execute("SELECT id,active,default_code,name->>'es_ES',company_id FROM product_template WHERE property_account_expense_id IS NOT NULL ORDER BY name->>'es_ES'")
for pid, act, dc, nm, co in CR.fetchall():
    p = P.browse(pid)
    cs = [(c, p.with_company(c).property_account_expense_id.code) for c in CIAS]
    vals = {v for _, v in cs if v}
    print('  %-6s %-12s %-60s %s%s' % (pid, dc or '', (nm or '')[:60], [v for _, v in cs], '' if act else ' ARCHIVADO'))
    if not co:
        ok(len(vals) == 1 and all(v for _, v in cs), 'producto %s incoherente entre compañías %s' % (nm or dc or pid, cs))
print('E. Diarios')
for j in env['account.journal'].with_context(active_test=False).search([('company_id', 'in', CIAS), ('type', 'in', ('sale', 'purchase'))], order='company_id,code'):
    a = j.with_company(j.company_id).default_account_id
    print('  cía %s %-6s %-40s %s %s' % (j.company_id.id, j.code, j.name[:40], a.code or '-', 'ARCH' if not j.active else ''))
    ok(a.code not in COM, 'diario %s cía %s con comodín %s' % (j.code, j.company_id.id, a.code))
    exp = {'F': '752000000', 'FACTU': '600001000', 'A': '700001000', 'D': '700001000', 'E': '700001000'}.get(j.code)
    if exp and j.type in ('sale', 'purchase'):
        ok(a.code == exp, 'diario %s cía %s: %s (esperado %s)' % (j.code, j.company_id.id, a.code, exp))
d = env['account.journal'].with_context(active_test=False).search([('company_id', '=', 1), ('code', '=', 'DUAIM')])
ok(len(d) == 1 and d.type == 'purchase' and not d.sii_enabled and d.active, 'DUAIM en RMS')
print('F. Empleados (activos) -> 465, y terceros')
for e in env['hr.employee'].sudo().search([('active', '=', True)]):
    wc = e.work_contact_id
    if not wc or wc.supplier_rank > 0:
        print('  (omitido) %s supplier_rank=%s' % (e.name, wc.supplier_rank if wc else '-'))
        continue
    vals = [wc.with_company(c).property_account_payable_id.code for c in CIAS]
    ok(vals == ['465000000'] * 3, 'empleado %s -> %s' % (e.name, vals))
print('  empleados activos verificados:', env['hr.employee'].sudo().search_count([('active', '=', True)]))
import base64, csv, io, os
if os.environ.get('CSV_B64'):
    for r in csv.DictReader(io.StringIO(base64.b64decode(os.environ['CSV_B64']).decode())):
        tgt = {'DEBERIA_400': '400000000', 'DEBERIA_410': '410000000', 'MIXTO_REVISAR': '400000000'}[r['veredicto']]
        for p in env['res.partner'].with_context(active_test=False).search([('vat', '=', r['nif']), ('name', '=', r['name'])]):
            if p.company_id and p.company_id.id not in CIAS:
                print('  (fuera de cías 1-3) %s id %s cía %s' % (p.name, p.id, p.company_id.id))
                continue
            vals = [p.with_company(c).property_account_payable_id.code for c in CIAS]
            emp = env['hr.employee'].sudo().search_count([('work_contact_id', '=', p.id), ('active', '=', True)])
            print('  %-45s %s -> %s%s' % (p.name[:45], tgt[:3], [v[:3] for v in vals], ' (empleado)' if emp else ''))
            ok(emp or vals == [tgt] * 3, 'tercero %s (%s): %s esperado %s' % (p.name, p.id, vals, tgt))
for pid, tgt in ((23394, '400000000'), (22805, '410000000')):
    p = env['res.partner'].browse(pid)
    vals = [p.with_company(c).property_account_payable_id.code for c in CIAS]
    print('  %s -> %s' % (p.name, [v[:3] for v in vals]))
    ok(vals == [tgt] * 3, '%s: %s' % (p.name, vals))
print('G. Ningún comodín referenciado por propiedades de compañía (ir.default, productos, partners, categorías, compañía)')
CR.execute("SELECT model,name FROM ir_model_fields WHERE relation='account.account' AND company_dependent")
for model, fname in CR.fetchall():
    tbl = env[model]._table
    for cid in CIAS:
        ids = [a.id for cd in COM for a in acc(cid, cd)]
        CR.execute("SELECT count(*) FROM %s WHERE (%s->>%%s)::int = ANY(%%s)" % (tbl, fname), (str(cid), ids))
        n = CR.fetchone()[0]
        if n:
            ok(False, '%s.%s cía %s: %s registros con comodín' % (model, fname, cid, n))
CR.execute("SELECT d.company_id,f.name,d.json_value FROM ir_default d JOIN ir_model_fields f ON f.id=d.field_id WHERE f.relation='account.account' AND d.company_id IN %s", (CIAS,))
for cid, fname, jv in CR.fetchall():
    a = AA.browse(int(jv)).with_company(cid)
    ok(a.code not in COM, 'ir.default %s cía %s -> %s' % (fname, cid, a.code))
CR.execute("""select conrelid::regclass::text, a.attname from pg_constraint c join pg_attribute a on a.attrelid=c.conrelid and a.attnum=any(c.conkey)
               where confrelid='account_account'::regclass and contype='f' order by 1,2""")
ids = tuple(a.id for cid in CIAS for cd in COM for a in acc(cid, cd))
for tbl, col in CR.fetchall():
    if tbl in ('account_move_line', 'account_account', 'account_partial_reconcile', 'account_analytic_line', 'account_account_res_company_rel'):
        continue
    CR.execute('SELECT count(*) FROM %s WHERE %s IN %%s' % (tbl, col), (ids,))
    n = CR.fetchone()[0]
    ok(n == 0, 'FK %s.%s apunta a un comodín (%s registros)' % (tbl, col, n))
for cid in CIAS:
    c = env['res.company'].browse(cid)
    print('  cía %s compañía: gasto %s ingreso %s valoración %s' % (cid, c.expense_account_id.with_company(c).code, c.income_account_id.with_company(c).code, c.account_stock_valuation_id.with_company(c).code))
print('H. Info: apuntes históricos en comodines y 624 (no se tocan)')
for cid in CIAS:
    for cd in COM + ('624000000', '631000000'):
        a = acc(cid, cd)
        CR.execute("SELECT count(*),count(*) filter (where parent_state='posted'),coalesce(sum(balance) filter (where parent_state='posted'),0) FROM account_move_line WHERE account_id=%s", (a.id,))
        n = CR.fetchone()
        if n[0]:
            print('  cía %s %s: %s apuntes (%s publicados, saldo %.2f)' % (cid, cd, n[0], n[1], n[2]))
print('FALLOS: %d' % len(fails))
