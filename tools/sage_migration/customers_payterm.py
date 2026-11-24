"""C2 · Plazo de pago 'Transferencia' para los CLIENTES con forma de pago JN, JP o RE en Sage (decisión de Jorge 24-nov).
SCRIPT APARTE (no va en run_all.sh): los clientes ya importados no se tocan salvo este relleno, y solo si NO tienen plazo de pago.
`odoo shell -d BD < customers_payterm.py` (ver run_customers_payterm.sh). Sin APPLY=1 = dry-run (rollback) con el recuento de lo que tocaría.
Idempotente: solo escribe property_payment_term_id cuando está vacío en las compañías operativas (1,2,3); la 2.ª ejecución = 0 cambios.
Un cliente que ya tiene plazo en alguna de las compañías NO se toca (se lista). Empareja por xmlid sage_mig.rmsetrjb_cliente_<cod>, ref = código
Sage o NIF (solo contactos comerciales, sin padre; los archivados no se tocan). Mismo NIF en varias fichas de Sage con formas distintas, o NIF que casa con varios contactos: se omite y se lista.
Variables: SAGE_PLAN (plan INFORME RMS-ET-RJB), SAGE_OUT (CSV de detalle), SAGE_CODES (JN,JP,RE), SAGE_COMPANIES (1,2,3), APPLY.
"""
import csv, os, re, collections

APPLY = os.environ.get('APPLY') == '1'
PLAN = os.environ['SAGE_PLAN']
OUT = os.environ.get('SAGE_OUT', '/tmp/clientes_plazo.csv')
CODES = {c.strip() for c in os.environ.get('SAGE_CODES', 'JN,JP,RE').split(',') if c.strip()}
CIDS = [int(c) for c in os.environ.get('SAGE_COMPANIES', '1,2,3').split(',') if c.strip()]
MOD = 'sage_mig'
Data = env['ir.model.data'].sudo()
P = env['res.partner'].with_context(active_test=False)
norm = lambda v: re.sub(r'[^A-Z0-9]', '', (v or '').upper())

xr = Data.search([('module', '=', MOD), ('name', '=', 'rmsetrjb_payterm_transferencia'), ('model', '=', 'account.payment.term')], limit=1)
term = env['account.payment.term'].browse(xr.res_id).exists() if xr else env['account.payment.term']
if not term and APPLY:
    raise SystemExit('FAIL: no existe el plazo sage_mig.rmsetrjb_payterm_transferencia (ejecuta antes payment_terms)')

# clientes de Sage (43x) con JN/JP/RE
it = csv.reader(open(PLAN, encoding='utf-8'))
h = [x.strip() for x in next(it)]
ip = h.index('Forma pago')
sage = collections.OrderedDict()
for r in it:
    if r and r[0].strip().startswith('43') and len(r) > ip and r[ip].strip() in CODES:
        sage[r[0].strip()] = (r[ip].strip(), norm(r[2]), ' '.join(r[1].split()))

# por NIF: formas distintas -> conflicto
by_nif = collections.defaultdict(set)
for code, (fp, nif, _n) in sage.items():
    if nif:
        by_nif[nif].add(fp)

rows, cnt, done = [], collections.Counter(), set()
for code, (fp, nif, name) in sage.items():
    cnt['sage_' + fp] += 1
    cnt['sage_total'] += 1
    p = P
    imd = Data.search([('module', '=', MOD), ('model', '=', 'res.partner'), ('name', '=', 'rmsetrjb_cliente_' + code)], limit=1)
    if imd:
        p = P.browse(imd.res_id).exists()
    if not p:
        p = P.search([('ref', '=', code), ('parent_id', '=', False)])
    if not p and nif:
        p = P.search([('vat', 'in', [nif, 'ES' + nif]), ('parent_id', '=', False)])   # solo contactos comerciales (los hijos heredan el NIF)
    if not p:
        cnt['sin_contacto'] += 1; rows.append([code, fp, name, 'sin_contacto', '']); continue
    if len(p) > 1:
        act = p.filtered('active')
        p = act if len(act) == 1 else p
    if len(p) > 1:
        cnt['ambiguo'] += 1; rows.append([code, fp, name, 'ambiguo_varios_contactos', ','.join(map(str, p.ids))]); continue
    if not p.active:
        cnt['archivado'] += 1; rows.append([code, fp, name, 'contacto_archivado', str(p.id)]); continue
    if nif and len(by_nif[nif]) > 1:
        cnt['conflicto_formas_mismo_nif'] += 1; rows.append([code, fp, name, 'conflicto_formas_mismo_nif', str(p.id)]); continue
    if p.id in done:
        cnt['duplicado_misma_ficha'] += 1; rows.append([code, fp, name, 'ya_tratado_en_otra_cuenta_sage', str(p.id)]); continue
    done.add(p.id)
    cur = {c: p.with_company(c).property_payment_term_id for c in CIDS}
    if any(cur.values()):
        cnt['ya_tiene_plazo'] += 1; rows.append([code, fp, name, 'ya_tiene_plazo', str(p.id)]); continue
    cnt['a_rellenar'] += 1
    rows.append([code, fp, name, 'rellenado' if APPLY else 'rellenaria', str(p.id)])
    cnt['rellenado_' + fp] += 1
    if APPLY:
        for c in CIDS:
            p.with_company(c).write({'property_payment_term_id': term.id})

with open(OUT, 'w', newline='', encoding='utf-8') as f:
    csv.writer(f).writerows([['codigo_sage', 'forma_pago', 'nombre', 'resultado', 'partner_id']] + rows)
print('RESULT %s' % dict(cnt))
print('RESULT clientes_que_tocaria=%d (JN %d, JP %d, RE %d) de %d clientes Sage con JN/JP/RE; plazo existe=%s' % (
    cnt['a_rellenar'], cnt['rellenado_JN'], cnt['rellenado_JP'], cnt['rellenado_RE'], cnt['sage_total'], bool(term)))
if APPLY:
    env.cr.commit(); print('COMMITTED')
else:
    env.cr.rollback(); print('ROLLBACK (dry-run; APPLY=1 aplica)')
