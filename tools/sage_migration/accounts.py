"""B3 · Plan de cuentas Sage -> Odoo 19 (account.account). Idempotente, nunca borra.

Se ejecuta con `odoo shell -d BD < accounts.py` (ver run_accounts.sh). Sin APPLY=1 simula y hace rollback.

Variables de entorno:
  SAGE_CSV         CSV normalizado del plan (obligatoria)
  SAGE_MAPPING     mapping/account_types.csv (obligatoria)
  SAGE_COMPANIES   'id:clave,...' compañías Odoo que reciben el plan, p.ej. '1:rms,2:et,3:rjb'
                   (xmlid sage_mig.<clave>_acc_<código Sage>). Vacío + SAGE_MAP_ONLY=1 -> solo informe de mapeo
  SAGE_CODE_MODE   sage (defecto, D3 = mantener longitud Sage: las cuentas l10n_es se pasan a 9/8 dígitos
                   rellenando con ceros y las de Sage se crean con su código)  |
                   l10n (mantiene los códigos l10n_es; las de Sage sin pareja toman los 6 primeros dígitos
                   si están libres o, si no, el código Sage completo; el código Sage queda en el xmlid)
  SAGE_TERCEROS    common (defecto: las subcuentas de tercero 400/401/407/410/411/419/430/431/433/436/438/440 NO
                   se crean como cuenta; irán como partner + cuenta común, D4) | accounts (se crean como cuentas)
  SAGE_IVA         base (defecto, IVA a la manera de Odoo: NO se crean las subcuentas de IVA por tipo de Sage
                   472xxxxxx, 477xxxxxx, 4750xxxxx, 4751xxxxx; solo las cuentas base 472000/477000/475000/475100,
                   a las que B7 agrega sus saldos y a las que apuntan los impuestos de l10n_es; se listan como
                   AGREGADA_BASE en el informe) | accounts (se crean como cuentas, comportamiento anterior)
  SAGE_NAMES       sage (defecto: el nombre Sage manda también en las cuentas emparejadas) | keep
  SAGE_MAP_ONLY    1 -> no escribe nada; clasifica el CSV contra el plan l10n_es de SAGE_REF_COMPANY (defecto 1)
  SAGE_REPORT      ruta del CSV de detalle (acción,código Sage,código Odoo,tipo,nombre,detalle)
  APPLY            1 -> commit
"""
import csv
import os
import re
import collections

APPLY = os.environ.get('APPLY') == '1'
CSV_PATH = os.environ['SAGE_CSV']
MAP_PATH = os.environ['SAGE_MAPPING']
MODE = os.environ.get('SAGE_CODE_MODE', 'sage')
TERC = os.environ.get('SAGE_TERCEROS', 'common')
NAMES = os.environ.get('SAGE_NAMES', 'sage')
IVA = os.environ.get('SAGE_IVA', 'base')
MAP_ONLY = os.environ.get('SAGE_MAP_ONLY') == '1'
REPORT = os.environ.get('SAGE_REPORT', '/tmp/sage_accounts_report.csv')
COMPANIES = [x.split(':') for x in os.environ.get('SAGE_COMPANIES', '').split(',') if x]
assert MODE in ('sage', 'l10n') and TERC in ('common', 'accounts') and NAMES in ('sage', 'keep') and IVA in ('base', 'accounts')

VALID_TYPES = {k for k, _ in env['account.account']._fields['account_type'].selection}
MAPPING = {}
COMMON = {}
for r in csv.DictReader(open(MAP_PATH, encoding='utf-8')):
    assert r['account_type'] in VALID_TYPES, r
    MAPPING[r['prefix']] = r['account_type']
    if r['common_code']:
        COMMON[r['prefix']] = r['common_code']


def norm_name(s):
    return re.sub(r'\s+', ' ', (s or '').strip().strip('"')).strip()


def num(s):
    try:
        return float((s or '0').replace(',', '.'))
    except ValueError:
        return 0.0


def read_sage(path):
    rows, seen = [], set()
    for r in csv.DictReader(open(path, encoding='utf-8')):
        code = r['Código'].strip()
        if not code.isalnum() or code in seen:
            continue
        seen.add(code)
        rows.append({'code': code, 'name': norm_name(r['Nombre']),
                     'saldo': abs(num(r['Debe'])) + abs(num(r['Haber']))})
    return rows


def classify(code):
    for n in range(len(code), 0, -1):
        if code[:n] in MAPPING:
            return MAPPING[code[:n]]
    return 'asset_current'


IVA_PREFIXES = ('472', '477', '4750', '4751')
IVA_BASE = {'472000', '477000', '475000', '475100'}


def iva_agregada(code):
    """Subcuenta de IVA por tipo de Sage (no la base) -> se agrega a la cuenta base en B7."""
    if IVA != 'base' or not code.startswith(IVA_PREFIXES):
        return None
    if code[:6] in IVA_BASE and set(code[6:]) <= {'0'}:
        return None                       # es la propia base
    for b in sorted(IVA_BASE):
        if code[:3] == b[:3] and (code[:3] != '475' or code[:4] == b[:4]):
            return b
    return None


def padded_root(code, length):
    """6 primeros dígitos si el resto son ceros (candidato a pareja l10n_es)."""
    return code[:6] if len(code) > 6 and set(code[6:]) <= {'0'} else None


detail = []


def log(cia, action, code, ocode, typ, name, info=''):
    detail.append([cia, action, code, ocode, typ, name, info])


def process(company, cia, rows):
    Acc = env['account.account'].with_company(company).with_context(lang='es_ES', active_test=False)
    Imd = env['ir.model.data'].sudo()
    L = max(len(r['code']) for r in rows)
    cnt = collections.Counter()
    accs = Acc.search([('company_ids', 'in', company.id)])
    by_code = {a.code: a for a in accs}
    pre = cia + '_acc_'
    xmap = {d.name: d.res_id for d in Imd.search([('module', '=', 'sage_mig'), ('model', '=', 'account.account'),
                                                   ('name', '=like', pre + '%')])}
    claimed = set(xmap.values())
    processed = set()

    def set_xid(xid, acc):
        Imd.create({'module': 'sage_mig', 'name': xid, 'model': 'account.account', 'res_id': acc.id, 'noupdate': True})
        xmap[xid] = acc.id
        claimed.add(acc.id)

    def set_code(acc, new, code):
        old = acc.code
        if old == new:
            return
        if new in by_code and by_code[new] != acc:
            cnt['conflict'] += 1
            log(cia, 'CONFLICT', code, old, acc.account_type, acc.name, 'código %s ya usado por otra cuenta' % new)
            return
        acc.code = new
        by_code.pop(old, None)
        by_code[new] = acc
        cnt['recoded'] += 1
        log(cia, 'RECODE', code, '%s>%s' % (old, new), acc.account_type, acc.name)

    def set_name(acc, name, code):
        if NAMES == 'keep' and acc.id not in {xmap.get(pre + code)}:
            return
        cur = acc.with_context(lang='es_ES').name
        if name and cur != name:
            acc.with_context(lang='es_ES').name = name
            cnt['renamed'] += 1
            log(cia, 'RENAME', code, acc.code, acc.account_type, name, 'antes: %s' % cur)

    # 1) cuentas Sage
    for r in rows:
        code, name = r['code'], r['name']
        xid = pre + code
        processed.add(xid)
        typ = classify(code)
        if TERC == 'common' and code[:3] in COMMON:
            cnt['tercero'] += 1
            continue
        base_iva = iva_agregada(code)
        if base_iva:
            cnt['iva_agregada_base'] += 1
            log(cia, 'AGREGADA_BASE', code, base_iva, typ, name, 'IVA a la manera de Odoo: saldo agregado a la cuenta base en B7')
            continue
        if code[0] in '89' and not r['saldo']:
            cnt['grupo89_sin_saldo'] += 1
            log(cia, 'SKIP', code, '', typ, name, 'grupo 8/9 sin saldo')
            continue
        acc = Acc.browse(xmap[xid]).exists() if xid in xmap else None
        if xid in xmap and not acc:
            cnt['conflict'] += 1
            log(cia, 'CONFLICT', code, '', typ, name, 'xmlid huérfano (cuenta borrada a mano)')
            continue
        if acc:
            if acc.account_type != typ and acc.id in claimed and not Imd.search_count(
                    [('model', '=', 'account.account'), ('res_id', '=', acc.id), ('module', '!=', 'sage_mig')]):
                cnt['tipo_distinto'] += 1
                log(cia, 'TYPE_DIFF', code, acc.code, acc.account_type, name, 'mapeo=%s' % typ)
            set_name(acc, name, code)
            cnt['unchanged'] += 0
            continue
        cand = by_code.get(code)
        if not cand:
            root = padded_root(code, L)
            cand = by_code.get(root) if root else None
        if cand and cand.id not in claimed:
            set_xid(xid, cand)
            cnt['paired'] += 1
            log(cia, 'PAIR', code, cand.code, cand.account_type, name, 'l10n_es: %s' % cand.with_context(lang='es_ES').name)
            if cand.account_type != typ:
                cnt['tipo_distinto'] += 1
                log(cia, 'TYPE_DIFF', code, cand.code, cand.account_type, name, 'mapeo=%s (se conserva el de l10n_es)' % typ)
            if MODE == 'sage':
                set_code(cand, code, code)
            if NAMES == 'sage':
                cur = cand.with_context(lang='es_ES').name
                if name and cur != name:
                    cand.with_context(lang='es_ES').name = name
                    cnt['renamed'] += 1
                    log(cia, 'RENAME', code, cand.code, cand.account_type, name, 'antes: %s' % cur)
            continue
        # crear
        ocode = code
        if MODE == 'l10n':
            root = padded_root(code, L) or code[:6]
            ocode = root if root not in by_code else code
        if ocode in by_code:
            cnt['conflict'] += 1
            log(cia, 'CONFLICT', code, ocode, typ, name, 'código ya existe (ocupado por cuenta no emparejada)')
            continue
        vals = {'code': ocode, 'name': name or code, 'account_type': typ, 'company_ids': [(6, 0, [company.id])]}
        if re.search(r'no usar', name, re.I):
            vals['active'] = False
        acc = Acc.create(vals)
        set_xid(xid, acc)
        by_code[ocode] = acc
        cnt['created'] += 1
        log(cia, 'CREATE', code, ocode, typ, name)

    # 2) recodificar el resto de cuentas l10n_es (solo modo sage)
    if MODE == 'sage':
        for a in accs:
            if a.id in claimed or not a.code.isdigit() or len(a.code) >= L:
                continue
            set_code(a, a.code.ljust(L, '0'), a.code)

    # 3) archivar (nunca borrar) lo creado por esta migración que ya no está en Sage
    for name_, rid in list(xmap.items()):
        if name_ in processed:
            continue
        a = Acc.browse(rid).exists()
        if a and a.active and not Imd.search_count([('model', '=', 'account.account'), ('res_id', '=', rid),
                                                    ('module', '!=', 'sage_mig')]):
            a.active = False
            cnt['archived'] += 1
            log(cia, 'ARCHIVE', name_[len(pre):], a.code, a.account_type, a.name, 'ya no está en el export Sage')

    changes = sum(cnt[k] for k in ('created', 'paired', 'renamed', 'recoded', 'archived'))
    print('RESULT cia=%s company=%s rows=%d changes=%d %s' % (cia, company.id, len(rows), changes, dict(cnt)))
    return cnt


def map_only(rows, label):
    ref = env['res.company'].browse(int(os.environ.get('SAGE_REF_COMPANY', 1)))
    accs = env['account.account'].with_company(ref).search([('company_ids', 'in', ref.id)])
    l10n = {a.code[:6]: a for a in accs}
    L = max(len(r['code']) for r in rows)
    agg = collections.defaultdict(collections.Counter)
    for r in rows:
        code = r['code']
        typ = classify(code)
        if code[:3] in COMMON:
            agg[code[:3]]['tercero'] += 1
            log(label, 'TERCERO', code, COMMON[code[:3]], typ, r['name'])
            continue
        if iva_agregada(code):
            agg[code[:3]]['agregada_base'] += 1
            log(label, 'AGREGADA_BASE', code, iva_agregada(code), typ, r['name'])
            continue
        root = padded_root(code, L)
        if code[0] in '89' and not r['saldo']:
            agg[code[:3]]['grupo89'] += 1
            continue
        if root and root in l10n:
            agg[code[:3]]['paired'] += 1
            log(label, 'PAIR', code, root, l10n[root].account_type, r['name'], 'mapeo=%s' % typ)
        else:
            agg[code[:3]]['create'] += 1
            log(label, 'CREATE', code, '', typ, r['name'])
    for p in sorted(agg):
        print('MAP %s %s %s %s' % (label, p, MAPPING.get(p) or classify(p + '000000'), dict(agg[p])))


rows = read_sage(CSV_PATH)
if MAP_ONLY:
    map_only(rows, os.environ.get('SAGE_LABEL', 'x'))
    env.cr.rollback()
else:
    for cid, cia in COMPANIES:
        process(env['res.company'].browse(int(cid)), cia, rows)
    if APPLY:
        env.cr.commit()
        print('COMMITTED')
    else:
        env.cr.rollback()
        print('ROLLBACK (simulación; APPLY=1 para aplicar)')
with open(REPORT, 'w', newline='', encoding='utf-8') as f:
    csv.writer(f).writerows([['cia', 'accion', 'codigo_sage', 'codigo_odoo', 'tipo', 'nombre', 'detalle']] + detail)
print('DETAIL %s (%d líneas)' % (REPORT, len(detail)))
