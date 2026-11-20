"""B7 · Lógica común de apertura y comparador (Python puro + helpers que reciben `env`).

Lo usan opening.py y compare_balances.py (se importa con sys.path desde OPEN_LIB).
Formato de entrada: ver formato_entrada.md (fuera de git, ~/Documentos/rms/sage/b7/).
"""
import csv
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal('0.00')
COMPANY_KEYS = {'1': 1, 'rms': 1, '2': 2, 'et': 2, '3': 3, 'rjb': 3}
CIA_KEY = {1: 'rms', 2: 'et', 3: 'rjb'}

# Decisión de Dani (IVA a la manera de Odoo): las subcuentas Sage de IVA y de Hacienda se AGREGAN
# a la cuenta base de Odoo (más específico primero).
AGG_ACCOUNTS = [
    ('4750', '475000000'), ('4751', '475100000'),
    ('472', '472000000'), ('477', '477000000'),
]

# Grupos de cartera: prefijos Sage del balance que controla cada uno.
# grupo -> (cuenta Odoo, prefijos Sage del balance que cubre)
GROUPS = {
    'cobro': ('430000000', ('430', '4310')),
    'cob_desc': ('431100000', ('4311',)),
    'cob_desc_deuda': ('520800000', ('5208',)),
    'impagado': ('431500000', ('4315',)),
    'pago': ('400000000', ('400', '401')),
    'acreedor': ('410000000', ('410', '411')),
    'ant_prov': ('407000000', ('407',)),
    'ant_cli': ('438000000', ('438',)),
}
PREFIX_GROUP = {p: g for g, (_a, ps) in GROUPS.items() for p in ps}
# prefijos que NUNCA van como línea normal (tercero / cartera): si tienen saldo y no hay grupo -> error
TERCERO_PREFIXES = ('400', '401', '407', '410', '411', '419', '430', '431', '433', '436', '438', '440')
# tipo de cartera -> (grupo, signo: +1 el saldo natural es deudor)
TIPOS = {
    'cobro': ('cobro', 1), 'impagado': ('impagado', 1), 'ant_prov': ('ant_prov', 1),
    'pago': ('pago', -1), 'acreedor': ('acreedor', -1), 'ant_cli': ('ant_cli', -1),
}
TIPO_ALIAS = {'anticipo_proveedor': 'ant_prov', 'anticipo_cliente': 'ant_cli', 'cobros': 'cobro', 'pagos': 'pago'}


def q2(x):
    return Decimal(x).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def parse_dec(s):
    s = (s or '').strip().replace(' ', '')
    if not s:
        return ZERO
    if ',' in s and '.' in s:
        if s.rfind(',') > s.rfind('.'):
            s = s.replace('.', '').replace(',', '.')
        else:
            s = s.replace(',', '')
    else:
        s = s.replace(',', '.')
    return q2(Decimal(s))


def parse_date(s):
    s = (s or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _hdr(h):
    h = unicodedata.normalize('NFKD', (h or '').strip().lower()).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '_', h).strip('_')


def read_csv(path):
    """Lee CSV (UTF-8, delimitador ; o ,), cabeceras normalizadas sin tildes. Devuelve lista de dicts + nº fila."""
    raw = open(path, encoding='utf-8-sig', newline='').read()
    first = raw.splitlines()[0] if raw else ''
    delim = ';' if first.count(';') >= first.count(',') else ','
    rd = csv.reader(raw.splitlines(), delimiter=delim)
    hdr = [_hdr(h) for h in next(rd)]
    rows = []
    for i, r in enumerate(rd, start=2):
        if not any(c.strip() for c in r):
            continue
        d = dict(zip(hdr, [c.strip() for c in r]))
        d['_row'] = i
        rows.append(d)
    return rows


def norm_nif(v):
    return re.sub(r'[^A-Z0-9]', '', (v or '').upper())


class PartnerIndex:
    """NIF normalizado -> partner id (con y sin prefijo de país)."""

    def __init__(self, partners):  # partners: iterable de (id, vat, active)
        self.idx = defaultdict(set)
        self.dups = 0
        for pid, vat, active in sorted(partners):
            n = norm_nif(vat)
            if not n:
                continue
            for k in {n, n[2:] if re.match(r'^[A-Z]{2}', n) and len(n) > 8 else n}:
                self.idx[k].add((0 if active else 1, pid))

    def find(self, nif):
        n = norm_nif(nif)
        cands = self.idx.get(n) or (self.idx.get(n[2:]) if re.match(r'^[A-Z]{2}', n) else None)
        if not cands:
            return None
        if len(cands) > 1:
            self.dups += 1
        return min(cands)[1]


def company_of(row):
    return COMPANY_KEYS.get((row.get('compania') or '').strip().lower())


def sage_account_balances(rows):
    """Balance Sage de UNA compañía -> (por_cuenta, grupos, stats, errores).

    por_cuenta: {codigo_odoo: [neto Decimal, importe_divisa Decimal, divisa]} (IVA agregado, 6/7 plegado a 129)
    grupos:    {grupo cartera: neto Decimal} (subcuentas de tercero y 4311/5208)
    """
    acc, grp, errs = {}, defaultdict(lambda: ZERO), []
    st = defaultdict(int)
    resultado = ZERO
    for r in rows:
        st['leidas'] += 1
        code = r.get('cuenta', '')
        if not code.isalnum():
            errs.append((r['_row'], 'balance', 'cuenta no válida: %r' % code))
            st['descartadas'] += 1
            continue
        try:
            debe, haber = parse_dec(r.get('debe')), parse_dec(r.get('haber'))
            imp_div = parse_dec(r.get('importe_divisa'))
        except Exception:
            errs.append((r['_row'], 'balance', 'importe no numérico en %s' % code))
            st['descartadas'] += 1
            continue
        net = debe - haber
        divisa = (r.get('divisa') or '').upper()
        if code[0] in '67':
            resultado += net
            st['plegadas_129'] += 1
            continue
        if code[0] in '89':
            if net:
                errs.append((r['_row'], 'balance', 'grupo 8/9 con saldo (no se migra): %s' % code))
                st['descartadas'] += 1
            else:
                st['grupo89_sin_saldo'] += 1
            continue
        g = next((PREFIX_GROUP[p] for p in sorted(PREFIX_GROUP, key=len, reverse=True) if code.startswith(p)), None)
        if g:
            grp[g] += net
            st['a_cartera'] += 1
            continue
        if code[:3] in TERCERO_PREFIXES:
            if net:
                errs.append((r['_row'], 'balance', 'subcuenta de tercero %s sin grupo de cartera' % code))
                st['descartadas'] += 1
            else:
                st['a_cartera'] += 1
            continue
        target = next((b for p, b in AGG_ACCOUNTS if code.startswith(p)), None)
        if target:
            st['iva_agregadas'] += 1
        else:
            target = code
            st['lineas'] += 1
        cur = acc.setdefault(target, [ZERO, ZERO, ''])
        cur[0] += net
        cur[1] += imp_div
        if divisa and divisa != 'EUR':
            cur[2] = divisa
    if resultado:
        cur = acc.setdefault('129000000', [ZERO, ZERO, ''])
        cur[0] += resultado
    for k in list(acc):
        if not acc[k][0] and not acc[k][1]:
            del acc[k]
    return acc, dict(grp), dict(st), errs


def parse_cartera(rows):
    """Cartera de UNA compañía -> (apuntes, stats, errores). Cada apunte = dict con signo deudor positivo."""
    out, errs = [], []
    st = defaultdict(int)
    for r in rows:
        st['leidas'] += 1
        tipo = (r.get('tipo') or '').lower()
        tipo = TIPO_ALIAS.get(tipo, tipo)
        problems = []
        if tipo not in TIPOS:
            problems.append('tipo desconocido %r' % tipo)
        if not norm_nif(r.get('nif')):
            problems.append('sin NIF')
        if not r.get('factura'):
            problems.append('sin nº de factura')
        fecha, venc = parse_date(r.get('fecha')), parse_date(r.get('vencimiento'))
        if not fecha:
            problems.append('fecha no válida')
        if not venc:
            problems.append('sin vencimiento')
        divisa = (r.get('divisa') or 'EUR').upper()
        try:
            imp = parse_dec(r.get('importe'))
            imp_eur = parse_dec(r.get('importe_eur')) if r.get('importe_eur') else (imp if divisa == 'EUR' else None)
        except Exception:
            problems.append('importe no numérico')
            imp = imp_eur = None
        if imp_eur is None:
            problems.append('divisa %s sin importe_eur' % divisa)
        desc = (r.get('descontado') or 'n').lower() in ('s', 'si', 'sí', '1', 'x', 'true')
        if desc and tipo != 'cobro':
            problems.append('solo los cobros pueden ir descontados')
        if problems:
            errs.append((r['_row'], 'cartera', '; '.join(problems)))
            st['descartadas'] += 1
            continue
        grupo, sign = TIPOS[tipo]
        out.append({'row': r['_row'], 'nif': r['nif'], 'factura': r['factura'], 'fecha': fecha, 'venc': venc,
                    'divisa': divisa, 'imp': sign * imp, 'imp_eur': sign * imp_eur, 'grupo': grupo,
                    'descontado': desc, 'tercero': r.get('tercero', '')})
        st['migradas'] += 1
        if desc:
            st['descontadas'] += 1
    return out, dict(st), errs


def build_target(bal_rows, cart_rows):
    """Líneas objetivo del asiento de apertura de una compañía.

    Devuelve dict(lines, stats, errors, controls). Cada línea: account (código Odoo), nif|None, name,
    venc|None, divisa, amount_currency, balance (deudor +).
    """
    acc, grp, bst, errs = sage_account_balances(bal_rows)
    cart, cst, cerrs = parse_cartera(cart_rows)
    errs = errs + cerrs
    lines = []
    for code, (net, imp_div, divisa) in sorted(acc.items()):
        lines.append({'account': code, 'nif': None, 'name': 'Apertura %s' % code, 'venc': None,
                      'divisa': divisa or 'EUR', 'amount_currency': imp_div if divisa else net, 'balance': net})
    csum = defaultdict(lambda: ZERO)
    for c in cart:
        g = 'cob_desc' if c['descontado'] else c['grupo']
        cur = c['divisa']
        name = '%s · fra %s' % (c['factura'], c['fecha'].isoformat())
        lines.append({'account': GROUPS[g][0], 'nif': c['nif'], 'name': name, 'venc': c['venc'], 'divisa': cur,
                      'amount_currency': c['imp'] if cur != 'EUR' else c['imp_eur'], 'balance': c['imp_eur']})
        csum[g] += c['imp_eur']
        if c['descontado']:
            lines.append({'account': GROUPS['cob_desc_deuda'][0], 'nif': c['nif'], 'name': name, 'venc': c['venc'],
                          'divisa': cur, 'amount_currency': -c['imp'] if cur != 'EUR' else -c['imp_eur'],
                          'balance': -c['imp_eur']})
            csum['cob_desc_deuda'] -= c['imp_eur']
    controls = []
    for g in GROUPS:
        sage, cart_sum = grp.get(g, ZERO), csum.get(g, ZERO)
        controls.append((g, sage, cart_sum, q2(sage - cart_sum)))
    total = sum((l['balance'] for l in lines), ZERO)
    return {'lines': lines, 'stats': {'balance': bst, 'cartera': cst}, 'errors': errs, 'controls': controls,
            'total': q2(total), 'grupos': grp, 'por_cuenta': acc}


# ---------- helpers con env (Odoo) ----------

def resolve_account(env, company, cia, code, cache):
    key = (company.id, code)
    if key in cache:
        return cache[key]
    imd = env['ir.model.data'].sudo().search([('module', '=', 'sage_mig'), ('model', '=', 'account.account'),
                                               ('name', '=', '%s_acc_%s' % (cia, code))], limit=1)
    acc = env['account.account'].browse(imd.res_id).exists() if imd else None
    if not acc:
        acc = env['account.account'].with_company(company).with_context(active_test=False).search(
            [('code', '=', code), ('company_ids', 'in', company.id)], limit=1)
    cache[key] = acc or None
    return cache[key]


def partner_index(env):
    ps = env['res.partner'].with_context(active_test=False).search_read([('vat', '!=', False)], ['vat', 'active'])
    return PartnerIndex([(p['id'], p['vat'], p['active']) for p in ps])
