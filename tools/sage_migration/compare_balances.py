"""B7 · Comparador Sage vs Odoo (plan §5.1 puntos 1-5 y 7). Solo lectura (no escribe en la BD).

Sage = balance.csv + cartera.csv (mismo formato que opening.py, con IVA agregado y 6/7 plegados a 129).
Odoo = apuntes publicados con fecha <= OPEN_DATE de cada compañía.
El tercero se identifica por el contacto (NIF), nunca por subcuenta.
Salida: OPEN_OUT.md (informe) y OPEN_OUT.csv (diferencias). Diferencia 0,00 en todo = cuadra.
Variables: OPEN_BALANCE, OPEN_CARTERA, OPEN_OUT, OPEN_DATE, OPEN_COMPANIES, OPEN_LIB, OPEN_BANCOS (opcional: CSV
compania,cuenta,saldo_eur,divisa,saldo_divisa del certificado bancario).
"""
import csv
import os
import sys
from collections import defaultdict
from datetime import date

sys.path.insert(0, os.environ['OPEN_LIB'])
import opening_common as oc  # noqa: E402

ODATE = date.fromisoformat(os.environ.get('OPEN_DATE') or '2027-01-01')
COMPANIES = [x.split(':') for x in os.environ.get('OPEN_COMPANIES', '1:rms,2:et,3:rjb').split(',') if x]
OUT = os.environ['OPEN_OUT']
ASIENTO = os.environ.get('OPEN_ASIENTO')      # formato real: asiento de apertura de Sage + plan (ver opening.py)
if ASIENTO:
    ast = oc.read_asiento(ASIENTO)
    plan = oc.read_plan(os.environ['OPEN_PLAN'])
    if not os.environ.get('OPEN_DATE') and ast['fecha']:
        ODATE = ast['fecha']
    COMPANIES = [[str(ast['cid']), oc.CIA_KEY.get(ast['cid'], str(ast['cid']))]]
    bal_all, cart_all = [{'compania': COMPANIES[0][1], '_row': 0}], []
else:
    bal_all = oc.read_csv(os.environ['OPEN_BALANCE'])
    cart_all = oc.read_csv(os.environ['OPEN_CARTERA'])
banc_all = oc.read_csv(os.environ['OPEN_BANCOS']) if os.environ.get('OPEN_BANCOS') else []
MoveLine = env['account.move.line']
pidx = oc.partner_index(env)
VAT_BASES = ('472000000', '477000000', '475000000', '475100000')
SECTIONS = ['1 Cuadre global', '2 Saldo por cuenta', '3 Saldo por tercero', '4 Vencimientos por mes',
            '5 Bancos', '7 Impuestos']
rows = []   # (sección, cia, clave, sage, odoo, dif)
notes = defaultdict(list)
counts = defaultdict(int)


def add(sec, cia, key, sage, odoo):
    sage, odoo = oc.q2(sage), oc.q2(odoo)
    dif = oc.q2(sage - odoo)
    counts[(sec, cia)] += 1
    rows.append((sec, cia, key, sage, odoo, dif))


def compare_dicts(sec, cia, s, o):
    for k in sorted(set(s) | set(o), key=str):
        add(sec, cia, k, s.get(k, oc.ZERO), o.get(k, oc.ZERO))


for cid, cia in COMPANIES:
    company = env['res.company'].browse(int(cid))
    brows = [r for r in bal_all if oc.company_of(r) == int(cid)]
    crows = [r for r in cart_all if oc.company_of(r) == int(cid)]
    if not brows:
        continue
    T = oc.build_target_asiento(ast, plan, ODATE) if ASIENTO else oc.build_target(brows, crows)
    for e in T['errors']:
        notes[cia].append('ENTRADA %s fila %s: %s' % (e[1], e[0], e[2]))
    dom = [('company_id', '=', company.id), ('parent_state', '=', 'posted'), ('date', '<=', ODATE)]
    code_of = lambda a: a.with_company(company).code  # noqa: E731

    # 1 · cuadre global
    g = MoveLine._read_group(dom, [], ['debit:sum', 'credit:sum'])[0]
    add(SECTIONS[0], cia, 'debe - haber (todos los apuntes <= %s)' % ODATE, oc.q2(g[0] or 0), oc.q2(g[1] or 0))
    for xn in ('open_prov', 'open_adj'):
        imd = env['ir.model.data'].sudo().search([('module', '=', 'sage_mig'), ('model', '=', 'account.move'),
                                                   ('name', '=', '%s_%s' % (cia, xn))], limit=1)
        mv = env['account.move'].browse(imd.res_id).exists() if imd else None
        if mv and mv.state == 'posted':
            add(SECTIONS[0], cia, 'asiento %s: debe - haber' % xn,
                oc.q2(sum(mv.line_ids.mapped('debit'))), oc.q2(sum(mv.line_ids.mapped('credit'))))
        elif xn == 'open_prov':
            notes[cia].append('no hay asiento open_prov publicado')

    # 2 · por cuenta (Sage: balance; grupos de cartera a su cuenta de Odoo)
    sage_acc = {k: v[0] for k, v in T['por_cuenta'].items()}
    # pólizas/financiación: cada disposición va a la cuenta de su banco (520007000, 520009000...), no a la genérica 520100000
    fin = defaultdict(lambda: oc.ZERO)
    for l in T['lines']:
        if 'cod_b4' in l and l['account'].startswith('5200') and l['account'] != oc.GROUPS['cob_desc_deuda'][0]:
            fin[l['account']] += l['balance']
    fin_accts = set(fin)
    for grp, net in T['grupos'].items():
        c = oc.GROUPS[grp][0]
        if grp == 'financiacion' and fin:
            for a, v in fin.items():
                sage_acc[a] = sage_acc.get(a, oc.ZERO) + v
            resto = net - sum(fin.values(), oc.ZERO)      # lo que el balance dice y la cartera no cubre
            if resto:
                sage_acc[c] = sage_acc.get(c, oc.ZERO) + resto
            continue
        sage_acc[c] = sage_acc.get(c, oc.ZERO) + net
    odoo_acc, odoo_cur = {}, {}
    for acc, bal, amt in MoveLine._read_group(dom, ['account_id'], ['balance:sum', 'amount_currency:sum']):
        odoo_acc[code_of(acc)] = oc.q2(bal or 0)
    for acc, cur, amt in MoveLine._read_group(dom + [('currency_id', '!=', company.currency_id.id)],
                                              ['account_id', 'currency_id'], ['amount_currency:sum']):
        odoo_cur[(code_of(acc), cur.name)] = oc.q2(amt or 0)
    odoo_acc = {k: v for k, v in odoo_acc.items() if v}
    compare_dicts(SECTIONS[1], cia, sage_acc, odoo_acc)

    # 3 · por tercero (contacto por NIF)
    sage_p = defaultdict(lambda: oc.ZERO)
    for l in T['lines']:
        if l.get('tercero'):                       # asiento real: mismo emparejado que opening.py
            pid, _via = oc.partner_for_line(env, pidx, l)
            if pid:
                sage_p[(l['account'], pid)] += l['balance']
        elif l['nif']:
            pid = pidx.find(l['nif'])
            sage_p[(l['account'], pid)] += l['balance']
        elif l.get('cod_b4'):                      # proveedor/acreedor sin NIF: contacto de A2/B4 por código Sage
            pid = oc.partner_by_b4_code(env, l['cod_b4'])
            if pid:
                sage_p[(l['account'], pid)] += l['balance']
    odoo_p = {}
    for acc, partner, bal in MoveLine._read_group(dom + [('partner_id', '!=', False)], ['account_id', 'partner_id'],
                                                  ['balance:sum']):
        if bal and (acc.account_type in ('asset_receivable', 'liability_payable')
                    or code_of(acc) in ('438000000', '520800000') or code_of(acc) in fin_accts):
            odoo_p[(code_of(acc), partner.id)] = oc.q2(bal or 0)
    odoo_p = {k: v for k, v in odoo_p.items() if v}
    compare_dicts(SECTIONS[2], cia, {'%s | contacto %s' % k: v for k, v in sage_p.items() if v},
                  {'%s | contacto %s' % k: v for k, v in odoo_p.items()})
    sin_venc = MoveLine.search_count(dom + [('partner_id', '!=', False), ('date_maturity', '=', False),
                                            ('account_id.account_type', 'in', ('asset_receivable', 'liability_payable'))])
    add(SECTIONS[3], cia, 'abiertos de tercero SIN vencimiento (debe ser 0)', oc.ZERO, oc.q2(sin_venc))

    # 4 · vencimientos por mes y cuenta
    sage_m = defaultdict(lambda: oc.ZERO)
    for l in T['lines']:
        if l['venc']:
            sage_m[(l['account'], l['venc'].strftime('%Y-%m'))] += l['balance']
    odoo_m = defaultdict(lambda: oc.ZERO)
    codes = {v[0] for v in oc.GROUPS.values()} | {l['account'] for l in T['lines'] if l['venc']}
    for acc, month, bal in MoveLine._read_group(dom + [('date_maturity', '!=', False)],
                                                ['account_id', 'date_maturity:month'], ['balance:sum']):
        if code_of(acc) in codes:
            odoo_m[(code_of(acc), month.strftime('%Y-%m'))] += oc.q2(bal or 0)
    compare_dicts(SECTIONS[3], cia, {'%s | %s' % k: v for k, v in sage_m.items() if v},
                  {'%s | %s' % k: v for k, v in odoo_m.items() if v})

    # 5 · bancos (572*): EUR y divisa; certificado opcional
    for code in sorted({c for c in set(sage_acc) | set(odoo_acc) if c.startswith(('572', '573'))}):
        add(SECTIONS[4], cia, '%s EUR' % code, sage_acc.get(code, oc.ZERO), odoo_acc.get(code, oc.ZERO))
        sd = T['por_cuenta'].get(code)
        if sd and sd[2]:
            add(SECTIONS[4], cia, '%s %s' % (code, sd[2]), sd[1], odoo_cur.get((code, sd[2]), oc.ZERO))
    for r in banc_all:
        if oc.company_of(r) == int(cid):
            code = r['cuenta']
            add(SECTIONS[4], cia, 'certificado %s EUR' % code, oc.parse_dec(r.get('saldo_eur')), odoo_acc.get(code, oc.ZERO))
            if r.get('divisa') and r['divisa'].upper() != 'EUR':
                add(SECTIONS[4], cia, 'certificado %s %s' % (code, r['divisa'].upper()),
                    oc.parse_dec(r.get('saldo_divisa')), odoo_cur.get((code, r['divisa'].upper()), oc.ZERO))

    # 7 · impuestos: grupo agregado (suma de subcuentas Sage 472*/477*/4750*/4751* = cuenta base de Odoo)
    for code in VAT_BASES:
        add(SECTIONS[5], cia, '%s (suma de subcuentas Sage = base Odoo)' % code, sage_acc.get(code, oc.ZERO),
            odoo_acc.get(code, oc.ZERO))

# informe
total = sum((abs(r[5]) for r in rows), oc.ZERO)
with open(OUT + '.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(['seccion', 'cia', 'clave', 'sage', 'odoo', 'diferencia'])
    for r in rows:
        if r[5]:
            w.writerow(r)
with open(OUT + '.md', 'w', encoding='utf-8') as f:
    f.write('# Comparador Sage vs Odoo a %s\n\n' % ODATE)
    f.write('**Diferencia absoluta total: %s** (%s)\n\n' % (str(total).replace('.', ','), 'CUADRA' if not total else 'HAY DIFERENCIAS'))
    f.write('Regla IVA: la suma de subcuentas Sage 472*, 477*, 4750*, 4751* se compara con la cuenta base de Odoo '
            '(472000000, 477000000, 475000000, 475100000).\n\n')
    f.write('| Sección | Cía | Comparaciones | Con diferencia | Dif. absoluta |\n|---|---|---|---|---|\n')
    for sec in SECTIONS:
        for cid, cia in COMPANIES:
            rr = [r for r in rows if r[0] == sec and r[1] == cia]
            if rr:
                f.write('| %s | %s | %d | %d | %s |\n' % (sec, cia, len(rr), sum(1 for r in rr if r[5]),
                                                           str(sum((abs(r[5]) for r in rr), oc.ZERO)).replace('.', ',')))
    bad = [r for r in rows if r[5]]
    if bad:
        f.write('\n## Diferencias\n\n| Sección | Cía | Clave | Sage | Odoo | Dif |\n|---|---|---|---|---|---|\n')
        for r in bad[:500]:
            f.write('| %s | %s | %s | %s | %s | %s |\n' % r)
    for cia, ns in notes.items():
        f.write('\n## Avisos %s\n' % cia + ''.join('- %s\n' % n for n in ns))
for sec in SECTIONS:
    print('SECTION %s comparaciones=%d diferencias=%d' % (sec, sum(1 for r in rows if r[0] == sec),
                                                          sum(1 for r in rows if r[0] == sec and r[5])))
print('RESULT diferencia_total=%s %s' % (total, 'OK' if not total else 'DIFF'))
