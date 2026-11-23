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
    # disposiciones de pólizas/financiación de importación: una línea por disposición con el banco como tercero y su vencimiento
    'financiacion': ('520100000', ('520009', '520007', '520100')),
}
PREFIX_GROUP = {p: g for g, (_a, ps) in GROUPS.items() for p in ps}
# prefijos que NUNCA van como línea normal (tercero / cartera): si tienen saldo y no hay grupo -> error
TERCERO_PREFIXES = ('400', '401', '407', '410', '411', '419', '430', '431', '433', '436', '438', '440')
# tipo de cartera -> (grupo, signo: +1 el saldo natural es deudor)
TIPOS = {
    'cobro': ('cobro', 1), 'impagado': ('impagado', 1), 'ant_prov': ('ant_prov', 1),
    'pago': ('pago', -1), 'acreedor': ('acreedor', -1), 'ant_cli': ('ant_cli', -1),
    'financiacion': ('financiacion', -1),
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
        if not norm_nif(r.get('nif')) and not (r.get('codigo') or '').strip()[:3] in ('400', '410'):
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
                    'descontado': desc, 'tercero': r.get('tercero', ''), 'cuenta': (r.get('cuenta') or '').strip(),
                    'codigo': (r.get('codigo') or '').strip()})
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
        lines.append({'account': c.get('cuenta') or GROUPS[g][0], 'nif': c['nif'], 'cod_b4': c.get('codigo', ''), 'name': name,
                      'venc': c['venc'], 'divisa': cur,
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


# ---------- formato REAL de Jorge: asiento de apertura de Sage (un asiento, subcuentas de tercero) ----------

# subcuentas de tercero -> cuenta base de Odoo (más específico primero). Lo que no esté aquí y empiece por un
# prefijo de TERCERO_PREFIXES va a prefijo(3)+'000000'.
TERCERO_BASE = [('4311', '431100000'), ('4315', '431500000'), ('4310', '430000000'), ('430', '430000000'),
                ('400', '400000000'), ('401', '400000000'), ('410', '410000000'), ('411', '410000000')]
# rol de B4 (xmlid sage_mig.rmsetrjb_<rol>_<código>) de las subcuentas de proveedor/acreedor
B4_ROL = {'400': 'proveedor', '410': 'acreedor'}


def parse_es(s):
    """Número en formato español: '.' miles, ',' decimal (siempre se quitan los puntos)."""
    s = (s or '').strip().replace(' ', '')
    return q2(Decimal(s.replace('.', '').replace(',', '.'))) if s else ZERO


def read_plan(path):
    """Plan de cuentas Sage (INFORME) -> {código: (nif, nombre)} (primera aparición)."""
    out = {}
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        code = (r.get('Código') or '').strip()
        if code.isalnum() and code not in out:
            out[code] = (re.sub(r'\s+', '', r.get('Nif') or ''), re.sub(r'\s+', ' ', (r.get('Nombre') or '')).strip())
    return out


def read_asiento(path):
    """Lee el listado 'ASIENTOS CONTABLES' de Sage (CSV del xlsx). Ignora cabeceras, TOTAL y pies de página.

    Devuelve dict(cid, empresa, ejercicio, fecha, asientos, lines, tot_debe, tot_haber, errors). Cada línea:
    row, cuenta, defn, debe, haber, fecha, asiento. Debe/Haber en formato español. Un solo asiento.
    """
    rows = list(csv.reader(open(path, encoding='utf-8-sig', newline='')))
    res = {'cid': None, 'empresa': '', 'ejercicio': '', 'lines': [], 'errors': [], 'tot_debe': None,
           'tot_haber': None}
    col = {}
    asiento, asientos, fechas = None, set(), set()
    for i, r in enumerate(rows, start=1):
        cells = [c.strip() for c in r]
        low = [_hdr(c) for c in cells]
        if 'empresa' in low:
            txt = cells[low.index('empresa') + 1] if low.index('empresa') + 1 < len(cells) else ''
            m = re.match(r'^(\d+)\s*-\s*(.+)$', txt)
            if m:
                res['cid'], res['empresa'] = int(m.group(1)), m.group(2).strip()
            if 'ejercicio' in low and low.index('ejercicio') + 1 < len(cells):
                res['ejercicio'] = cells[low.index('ejercicio') + 1]
            continue
        if 'cuenta' in low and 'debe' in low and 'haber' in low:
            col = {n: low.index(n) for n in ('asiento', 'fecha', 'cuenta', 'definicion_cuenta', 'concepto', 'debe', 'haber')
                   if n in low}
            continue
        if not col:
            continue
        concepto = cells[col['concepto']] if col.get('concepto') is not None and col['concepto'] < len(cells) else ''
        if concepto.upper().startswith('TOTAL GENERAL'):
            try:
                res['tot_debe'], res['tot_haber'] = parse_es(cells[col['debe']]), parse_es(cells[col['haber']])
            except Exception:
                pass
            continue
        g = lambda n: cells[col[n]] if n in col and col[n] < len(cells) else ''  # noqa: E731
        cuenta = g('cuenta')
        if not re.fullmatch(r'[0-9]{6,9}', cuenta):
            continue
        fecha = parse_date(g('fecha'))
        if not fecha:
            res['errors'].append((i, 'asiento', 'línea sin fecha válida (cuenta %s)' % cuenta))
            continue
        if g('asiento'):
            asiento = g('asiento')
        asientos.add(asiento)
        fechas.add(fecha)
        try:
            debe, haber = parse_es(g('debe')), parse_es(g('haber'))
        except Exception:
            res['errors'].append((i, 'asiento', 'importe no numérico en %s' % cuenta))
            continue
        res['lines'].append({'row': i, 'cuenta': cuenta, 'defn': g('definicion_cuenta'), 'debe': debe, 'haber': haber,
                             'fecha': fecha, 'asiento': asiento})
    res['asientos'], res['fecha'] = sorted(x or '' for x in asientos), (min(fechas) if fechas else None)
    if len(asientos) > 1:
        res['errors'].append((0, 'asiento', 'hay %d asientos distintos (se espera uno solo)' % len(asientos)))
    if len(fechas) > 1:
        res['errors'].append((0, 'asiento', 'hay %d fechas distintas (se espera una)' % len(fechas)))
    return res


def tercero_base(code):
    """Cuenta base de Odoo si `code` es subcuenta de tercero, si no None."""
    if code[:3] not in TERCERO_PREFIXES:
        return None
    for p, b in TERCERO_BASE:
        if code.startswith(p):
            return b
    return code[:3] + '000000'


def build_target_asiento(asiento, plan, odate):
    """Líneas objetivo (mismo formato interno que build_target) desde un asiento real + plan de cuentas.

    - subcuenta de tercero -> línea en la cuenta base con el NIF del plan (`nif`), `sage_code`/`tname` para
      emparejar el contacto; vencimiento único = fecha de apertura (el asiento real no trae cartera);
    - 472/477/4750/4751 -> agregadas a la cuenta base; 6/7 con saldo -> error (apertura no lleva resultados);
    - resto -> una línea por cuenta.
    """
    lines, errs = [], list(asiento['errors'])
    por_cuenta, agg = {}, defaultdict(lambda: ZERO)
    st = defaultdict(int)
    for l in asiento['lines']:
        st['leidas'] += 1
        code, net = l['cuenta'], l['debe'] - l['haber']
        if l['debe'] and l['haber']:
            st['debe_y_haber'] += 1
        if not net:
            st['a_cero'] += 1
            continue
        if code[0] in '6789':
            errs.append((l['row'], 'balance', 'cuenta de grupo %s en un asiento de apertura: %s' % (code[0], code)))
            continue
        base = tercero_base(code)
        if base:
            nif, nombre = plan.get(code, ('', ''))
            lines.append({'account': base, 'nif': nif or None, 'name': 'Apertura %s' % code, 'venc': odate,
                          'divisa': 'EUR', 'amount_currency': net, 'balance': net, 'sage_code': code,
                          'tname': nombre, 'tercero': True})
            st['terceros'] += 1
            st['terceros_' + base[:3]] += 1
            continue
        target = next((b for p, b in AGG_ACCOUNTS if code.startswith(p)), None)
        if target:
            agg[target] += net
            st['iva_agregadas'] += 1
            continue
        lines.append({'account': code, 'nif': None, 'name': 'Apertura %s' % code, 'venc': None, 'divisa': 'EUR',
                      'amount_currency': net, 'balance': net, 'sage_code': code, 'tname': plan.get(code, ('', ''))[1],
                      'tercero': False})
        st['lineas'] += 1
    for target, net in sorted(agg.items()):
        if net:
            lines.append({'account': target, 'nif': None, 'name': 'Apertura %s' % target, 'venc': None,
                          'divisa': 'EUR', 'amount_currency': net, 'balance': net, 'sage_code': target, 'tname': '',
                          'tercero': False})
    for l in lines:
        c = por_cuenta.setdefault(l['account'], [ZERO, ZERO, ''])
        c[0] += l['balance']
        c[1] += l['balance']
    total = q2(sum((l['balance'] for l in lines), ZERO))
    sd, sh = sum((l['debe'] for l in asiento['lines']), ZERO), sum((l['haber'] for l in asiento['lines']), ZERO)
    controls = []
    if asiento['tot_debe'] is not None:
        controls.append(('total_fichero_debe', q2(sd), asiento['tot_debe'], q2(sd - asiento['tot_debe'])))
        controls.append(('total_fichero_haber', q2(sh), asiento['tot_haber'], q2(sh - asiento['tot_haber'])))
    return {'lines': lines, 'stats': {'balance': dict(st), 'cartera': {}}, 'errors': errs, 'controls': controls,
            'total': total, 'grupos': {}, 'por_cuenta': por_cuenta}


def partner_by_b4_code(env, code):
    """Proveedor/acreedor sin NIF -> contacto de B4/A2 por xmlid sage_mig.rmsetrjb_<rol>_<código>."""
    rol = B4_ROL.get((code or '')[:3])
    imd = env['ir.model.data'].sudo().search([('module', '=', 'sage_mig'), ('model', '=', 'res.partner'),
                                               ('name', '=', 'rmsetrjb_%s_%s' % (rol, code))], limit=1) if rol else None
    p = env['res.partner'].with_context(active_test=False).browse(imd.res_id).exists() if imd else None
    return p.id if p else None


def partner_for_line(env, pidx, line):
    """Contacto de una línea de tercero del asiento real -> (partner_id|None, vía|motivo).

    Orden: xmlid de B4 por código (400->proveedor, 410->acreedor) > NIF del plan > ref == código Sage.
    Motivos si no empareja: 'sin NIF', 'NIF placeholder', 'NIF sin contacto', 'sin contacto'; se añade ' · NO USAR'
    si el nombre del plan está marcado así.
    """
    code, nif = line['sage_code'], line.get('nif') or ''
    nousar = bool(re.search(r'(?i)no\s*usar', line.get('tname') or ''))
    rol = B4_ROL.get(code[:3])
    if rol:
        imd = env['ir.model.data'].sudo().search([('module', '=', 'sage_mig'), ('model', '=', 'res.partner'),
                                                   ('name', '=', 'rmsetrjb_%s_%s' % (rol, code))], limit=1)
        p = env['res.partner'].with_context(active_test=False).browse(imd.res_id).exists() if imd else None
        if p:
            return p.id, 'xmlid B4'
    n = norm_nif(nif)
    if n and len(set(n)) > 1 and len(n) >= 5:
        pid = pidx.find(n)
        if pid:
            return pid, 'NIF'
    p = env['res.partner'].with_context(active_test=False).search([('ref', '=', code)], limit=2)
    if len(p) == 1:
        return p.id, 'ref'
    if not n:
        why = 'sin NIF'
    elif len(set(n)) == 1 or len(n) < 5:
        why = 'NIF placeholder'
    else:
        why = 'NIF sin contacto'
    return None, why + (' · NO USAR' if nousar else '')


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
