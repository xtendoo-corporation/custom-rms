"""B4 · Terceros Sage (RMS-ET-RJB) -> res.partner compartidos (Odoo 19). Idempotente, nunca borra.

Se ejecuta con `odoo shell -d BD < partners.py` (ver run_partners.sh). Sin APPLY=1 simula y hace rollback.

Qué hace
  * Lee las subcuentas de tercero 40x (proveedor), 41x (acreedor) y 43x (cliente) del plan de cuentas,
    más la ficha de proveedor (IBAN, país, tipo, retención, forma de pago) si existe.
  * Respeta B2 (calidad_terceros.xlsx): hoja `excluir` (NO USAR) no se migra; los terceros de la hoja
    `dudas` cuyo tipo esté en SAGE_BLOCK tampoco (van al informe para Jorge).
  * Une por NIF normalizado (una ficha = cliente + proveedor + acreedor) y EMPAREJA con los contactos
    existentes (xmlid previo > NIF). No crea duplicados. Solo rellena campos vacíos: nunca pisa un dato
    de Odoo; las diferencias van al informe como conflicto.
  * Contactos compartidos (company_id vacío). xmlid por cuenta Sage: sage_mig.rmsetrjb_<cliente|proveedor|acreedor>_<código>.
  * Propiedades por compañía (posición fiscal, plazo, modo de pago), IBAN (res.partner.bank, validado con
    schwifty), código Sage en `ref`, etiqueta de retención IRPF.
  * Nunca borra. Si un contacto CREADO por la migración deja de salir en el export, se archiva.

Variables de entorno
  SAGE_PLAN      CSV normalizado del plan de cuentas (obligatoria)
  SAGE_PROV      CSV normalizado de proveedores RMS-ET-RJB (obligatoria)
  SAGE_CALIDAD   calidad_terceros.xlsx de B2 (obligatoria)
  SAGE_TERMS     mapeo_formas_pago.csv de B5 (obligatoria para plazos)
  SAGE_COMPANIES ids de compañía para las propiedades, p.ej. '1,2,3' (defecto)
  SAGE_REF_FIELD campo donde va el código Sage principal (defecto 'ref'; '' = no guardarlo)
  SAGE_REF_MODE  principal (defecto: cliente > proveedor > acreedor, el menor código) | all (todos, separados por ' / ')
  SAGE_BLOCK     tipos de duda de B2 que bloquean la migración, separados por '|'
                 (defecto: todos salvo IBAN y NO USAR con importes; '' = no bloquear ninguno)
  SAGE_REACTIVATE 0 (defecto): un contacto archivado que empareja por NIF con un tercero de Sage se enlaza y SIGUE ARCHIVADO; 1 = se reactiva
  SAGE_FP_MAP    mapping/tipo_iva_posicion_fiscal.csv (opcional): reglas (orden, tipo_iva, zona, nif_prefijo -> posición fiscal l10n_es)
  SAGE_FP_APPLY  0 (defecto): SIMULA, lista las asignaciones en posiciones_fiscales_propuesta.csv sin aplicarlas (a la espera de
                 que Jorge confirme); 1 = asigna la posición si el contacto no tiene ninguna en esa compañía
  SAGE_OUT       carpeta de salida (defecto /tmp/b4_out): detalle.csv y dudas_jorge.xlsx
  APPLY          1 -> commit
"""
import csv
import collections
import difflib
import os
import re
import unicodedata

APPLY = os.environ.get('APPLY') == '1'
PLAN = os.environ['SAGE_PLAN']
PROV = os.environ['SAGE_PROV']
CALIDAD = os.environ['SAGE_CALIDAD']
TERMS = os.environ.get('SAGE_TERMS', '')
COMP_IDS = [int(x) for x in os.environ.get('SAGE_COMPANIES', '1,2,3').split(',') if x]
REF_FIELD = os.environ.get('SAGE_REF_FIELD', 'ref')
REF_MODE = os.environ.get('SAGE_REF_MODE', 'principal')
OUT = os.environ.get('SAGE_OUT', '/tmp/b4_out')
DEFAULT_BLOCK = ('Sin NIF|NIF placeholder|NIF con dígito de control incorrecto|NIF formato no reconocido|'
                 'Mismo NIF, nombre distinto|Mismo nombre, NIF distinto')
BLOCK = {x for x in os.environ.get('SAGE_BLOCK', DEFAULT_BLOCK).split('|') if x}
FP_MAP = os.environ.get('SAGE_FP_MAP', '')
FP_APPLY = os.environ.get('SAGE_FP_APPLY', '0') == '1'
REACTIVATE = os.environ.get('SAGE_REACTIVATE', '0') == '1'
assert REF_MODE in ('principal', 'all')
os.makedirs(OUT, exist_ok=True)

MOD = 'sage_mig'
CIA = 'rmsetrjb'
ROLES = {'43': 'cliente', '40': 'proveedor', '41': 'acreedor'}
RORD = {'cliente': 0, 'proveedor': 1, 'acreedor': 2}
TAG_PREFIX = 'Sage retención'

Partner = env['res.partner'].with_context(tracking_disable=True, mail_create_nolog=True, mail_notrack=True,
                                           no_vat_validation=True)
Data = env['ir.model.data'].sudo()
Bank = env['res.partner.bank'].with_context(tracking_disable=True)
detail = []          # filas del CSV de detalle
cnt = collections.Counter()
changes = [0]


def log(accion, rol='', codigos='', campo='', sage='', odoo='', nota=''):
    detail.append([accion, rol, codigos, campo, sage, odoo, nota])


def chg(n=1):
    changes[0] += n


# ------------------------------------------------------------------ normalización
def strip_accents(s):
    s = unicodedata.normalize('NFD', s or '')
    return ''.join(c for c in s if not unicodedata.combining(c))


def nn(s):                                  # mismo criterio que B2
    s = re.sub(r'[\s\-\.\/_]', '', s or '').upper()
    if re.fullmatch(r'ES[0-9A-Z]{9}', s):
        s = s[2:]
    return s


def vat_key(s):                              # clave de emparejamiento con lo que hay en Odoo
    return nn(re.sub(r'[^A-Za-z0-9]', '', s or ''))


def cl(s):
    return re.sub(r'\s+', ' ', (s or '').replace('"NO USAR"', '')).strip()


def nkey(s):
    s = strip_accents(s).upper()
    s = re.sub(r'[^A-Z0-9 ]', ' ', s)
    s = re.sub(r'\b(S ?L ?U?|S ?A ?U?|SL|SA|SLU|SC|CB)\b', '', s)
    return ' '.join(s.split())


def sim(a, b):
    return difflib.SequenceMatcher(None, nkey(a), nkey(b)).ratio()


def flat(s):
    return re.sub(r'[^a-z0-9]', '', strip_accents(s or '').lower())


def num(s):
    try:
        return float((s or '').strip().replace('.', '').replace(',', '.'))
    except ValueError:
        return 0.0


# ------------------------------------------------------------------ lectura de entradas
plan_rows = list(csv.DictReader(open(PLAN, encoding='utf-8')))
ph = [r for r in csv.reader(open(PROV, encoding='utf-8', newline=''), delimiter=';') if r]
PH = {c: i for i, c in enumerate(ph[0])}
ficha = {r[0].strip(): r for r in ph[1:] if len(r) == len(ph[0])}
# columnas duplicadas por nombre en la ficha (Nombre, Dirección, Email...): se usan índices fijos
I = dict(nombre=1, comercial=2, cp=3, pob=4, prov=5, cif=6, email=7, banco=8, dir=9, iban=10, cuenta=11, tel=12,
         pais=16, tipo=23, dir2=26, cp2=27, pob2=28, prov2=29, email2=31, pago=33, ret=46, ret_cod=47, ret_nom=48,
         ret_pct=49, web=58, x349=59)


def fv(r, k):
    return (r[I[k]] if r and len(r) > I[k] else '').strip()


import openpyxl  # noqa: E402  (disponible en el contenedor de Odoo)

wb = openpyxl.load_workbook(CALIDAD, read_only=True)
excluir = set()
for r in list(wb['excluir'].iter_rows(values_only=True))[1:]:
    if r[0] == 'RMS-ET-RJB':
        excluir.add(str(r[1]).strip())
dudas = collections.defaultdict(set)       # código -> tipos de duda
dudas_rows = []
for r in list(wb['dudas'].iter_rows(values_only=True))[1:]:
    dudas_rows.append(r)
    if r[2] == 'RMS-ET-RJB':
        dudas[str(r[3]).strip()].add(r[0])

# ------------------------------------------------------------------ terceros
recs = []
cnt['filas_plan'] = len(plan_rows)
for r in plan_rows:
    c = r['Código'].strip()
    rol = ROLES.get(c[:2])
    if not rol:
        cnt['fuera_alcance_no_tercero'] += 1
        continue
    f = ficha.get(c)
    nombre = cl(r['Nombre'])
    rec = dict(codigo=c, rol=rol, nombre=nombre, nif=nn(r['Nif']), nif_raw=r['Nif'].strip(),
               email=(r['Email'] or '').strip() or fv(f, 'email2') or fv(f, 'email'),
               dir=r['Dirección'].strip() or fv(f, 'dir2') or fv(f, 'dir'),
               cp=r['Cp'].strip() or fv(f, 'cp2') or fv(f, 'cp'),
               pob=r['Población'].strip() or fv(f, 'pob2') or fv(f, 'pob'),
               prov=r['Provincia'].strip() or fv(f, 'prov2') or fv(f, 'prov'),
               pago=(r['Forma pago'] or '').strip() or fv(f, 'pago'),
               tel=fv(f, 'tel'), web=fv(f, 'web'), comercial=fv(f, 'comercial'),
               pais=fv(f, 'pais'), tipo=fv(f, 'tipo'),
               iban=re.sub(r'\s', '', fv(f, 'iban') + fv(f, 'cuenta')),
               ret=fv(f, 'ret') == 'Sí', ret_pct=fv(f, 'ret_pct'), ret_nom=fv(f, 'ret_nom'),
               tipo_iva=(r.get('Tipo iva') or '').strip(), x349=fv(f, 'x349'), ficha=bool(f), debe=num(r['Debe']), haber=num(r['Haber']))
    rec['nousar'] = 'NO USAR' in r['Nombre'].upper()
    recs.append(rec)
cnt['terceros_plan'] = len(recs)
cnt.update({'terceros_' + k: v for k, v in collections.Counter(x['rol'] for x in recs).items()})

migrar = []
for x in recs:
    if x['nousar'] or x['codigo'] in excluir:
        cnt['excluidos_no_usar'] += 1
        cnt['excluidos_no_usar_' + x['rol']] += 1
        log('excluido', x['rol'], x['codigo'], 'NO USAR', nota='B2 hoja excluir')
        continue
    bl = dudas.get(x['codigo'], set()) & BLOCK
    if bl:
        t = sorted(bl)[0]
        cnt['bloqueados_dudas'] += 1
        cnt['bloqueado: ' + t] += 1
        log('bloqueado_duda', x['rol'], x['codigo'], t, nota='; '.join(sorted(bl)))
        continue
    migrar.append(x)
cnt['a_migrar'] = len(migrar)

# grupos por NIF normalizado (las cuentas migrables sin NIF van cada una en su grupo)
groups = collections.OrderedDict()
for x in migrar:
    key = ('nif', x['nif']) if x['nif'] else ('cod', x['codigo'])
    groups.setdefault(key, []).append(x)
cnt['grupos'] = len(groups)

# ------------------------------------------------------------------ referencias de Odoo
companies = env['res.company'].browse(COMP_IDS)
countries = {}
for c in env['res.country'].with_context(lang='es_ES').search([]):
    countries[flat(c.name)] = c
for c in env['res.country'].search([]):
    countries.setdefault(flat(c.name), c)
    countries.setdefault(c.code.lower(), c)
countries['reinounido'] = countries.get('unitedkingdom', countries.get('gb'))
countries['estadosunidosdeamerica'] = countries.get('unitedstates', countries.get('us'))
spain = env.ref('base.es')
states = {flat(s.name): s for s in env['res.country.state'].search([('country_id', '=', spain.id)])}
STATE_ALIAS = {'coruna': 'acoruna', 'lacoruna': 'acoruna', 'baleares': 'illesbalears', 'islasbaleares': 'illesbalears',
               'lasplamas': 'laspalmas', 'tenerife': 'santacruzdetenerife', 'vizcaya': 'bizkaia',
               'guipuzcoa': 'gipuzkoa', 'alava': 'araba', 'lerida': 'lleida', 'gerona': 'girona',
               'orense': 'ourense', 'castellon': 'castellondelaplana', 'alicante': 'alicantealacant',
               'valencia': 'valenciavalencia'}


def find_state(name):
    k = flat(name)
    if not k:
        return None
    k = STATE_ALIAS.get(k, k)
    if k in states:
        return states[k]
    for sk, s in states.items():
        if sk.startswith(k) or k.startswith(sk):
            return s
    return None


def find_country(x):
    if x['pais']:
        c = countries.get(flat(x['pais']))
        if c:
            return c
    m = re.match(r'^([A-Z]{2})', x['nif'])
    if m and countries.get(m.group(1).lower()):
        return countries[m.group(1).lower()]
    if x['nif']:
        return spain
    return None


def fp(name, cid):
    return env['account.fiscal.position'].with_context(lang='es_ES').search(
        [('name', '=', name), ('company_id', '=', cid)], limit=1)


FP = {}
for c in companies:
    FP[c.id] = {'Comunitario': fp('Régimen Intracomunitario', c.id), 'Extracomunitario': fp('Régimen Extracomunitario', c.id)}

UE = {'AT', 'BE', 'BG', 'CY', 'CZ', 'DE', 'DK', 'EE', 'FI', 'FR', 'GR', 'EL', 'HR', 'HU', 'IE', 'IT', 'LT', 'LU', 'LV',
      'MT', 'NL', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK'}
SPECIAL_CP = ('35', '38', '51', '52')
FP_RULES = []
if FP_MAP and os.path.exists(FP_MAP):
    FP_RULES = sorted(csv.DictReader(open(FP_MAP, encoding='utf-8')), key=lambda r: int(r['orden']))
fp_prop = []          # filas de la propuesta


def zona_iva(x, pais):
    cc = pais.code if pais else ''
    if cc == 'ES' or (not cc and x['nif']):
        k = flat(x['prov'])
        if (k in ('laspalmas', 'santacruzdetenerife', 'tenerife', 'ceuta', 'melilla') or x['cp'][:2] in SPECIAL_CP):
            return 'canarias_ceuta_melilla'
        return 'es_peninsula'
    if cc in UE:
        return 'ue'
    if cc:
        return 'no_ue'
    return 'desconocida'


def regla_fp(x, pais):
    z = zona_iva(x, pais)
    for r in FP_RULES:
        if r['tipo_iva'] and r['tipo_iva'] != x['tipo_iva']:
            continue
        if r['zona'] and r['zona'] != z:
            continue
        if r['nif_prefijo'] and not x['nif'].startswith(r['nif_prefijo']):
            continue
        return z, r
    return z, None


TERM_BY_CODE, MODE_OF_CODE = {}, {}
if TERMS and os.path.exists(TERMS):
    for r in csv.DictReader(open(TERMS, encoding='utf-8-sig'), delimiter=';'):
        if r['crear'] == 'S':
            xid = r['xmlid'].split('.', 1)[1]
            rec = Data.search([('module', '=', MOD), ('name', '=', xid), ('model', '=', 'account.payment.term')], limit=1)
            if rec:
                TERM_BY_CODE[r['codigo']] = env['account.payment.term'].browse(rec.res_id)
                MODE_OF_CODE[r['codigo']] = r['modo']
HAS_MODE = 'customer_payment_mode_id' in env['res.partner']._fields
MODES = {}
if HAS_MODE:
    for d in Data.search([('module', '=', MOD), ('model', '=', 'account.payment.mode')]):
        m = re.match(r'.*_paymode_(.+)_(in|out)$', d.name)
        if m:
            mode = env['account.payment.mode'].browse(d.res_id)
            if mode.exists():
                MODES[(mode.company_id.id, m.group(1), m.group(2))] = mode

try:
    from schwifty import IBAN
except Exception:
    IBAN = None


def iban_ok(s):
    if not IBAN:
        return None
    try:
        return str(IBAN(s))
    except Exception:
        return False


# ------------------------------------------------------------------ xmlid helpers
def xid_name(rol, codigo):
    return f'{CIA}_{rol}_{codigo}'


def xid_get(name, model='res.partner'):
    d = Data.search([('module', '=', MOD), ('name', '=', name), ('model', '=', model)], limit=1)
    if d:
        rec = env[model].with_context(active_test=False).browse(d.res_id)
        return rec if rec.exists() else None
    return None


def xid_set(name, rec):
    d = Data.search([('module', '=', MOD), ('name', '=', name)], limit=1)
    if d:
        if d.res_id != rec.id or d.model != rec._name:
            log('conflicto', '', name, 'xmlid', odoo=f'{d.model},{d.res_id}', sage=f'{rec._name},{rec.id}',
                nota='xmlid ya apuntaba a otro registro: no se reasigna')
            cnt['conflictos_xmlid'] += 1
        return False
    Data.create({'module': MOD, 'name': name, 'model': rec._name, 'res_id': rec.id, 'noupdate': True})
    chg()
    cnt['xmlid_creados'] += 1
    return True


# ------------------------------------------------------------------ duplicados por NIF antes
def dup_nif():
    env.cr.execute("""select regexp_replace(regexp_replace(upper(vat),'[^A-Z0-9]','','g'),'^ES([0-9A-Z]{9})$','\\1') v, count(*)
                      from res_partner where active and parent_id is null and vat is not null and vat<>''
                      group by 1 having count(*)>1""")
    return {v: n for v, n in env.cr.fetchall()}


dups_antes = dup_nif()
cnt['dup_nif_activos_antes'] = len(dups_antes)

# índice de contactos existentes por NIF (solo raíz)
by_vat = collections.defaultdict(list)
for p in env['res.partner'].with_context(active_test=False).search([('parent_id', '=', False), ('vat', '!=', False)]):
    by_vat[vat_key(p.vat)].append(p)

# ------------------------------------------------------------------ proceso por grupo
def comp_score(x):
    return sum(bool(x[k]) for k in ('email', 'dir', 'cp', 'pob', 'iban'))


def first(group, k):
    for x in group:
        if x[k]:
            return x[k]
    return ''


def is_empty(v):
    return v is False or v is None or v == ''


def fill(p, vals, group_label, rol):
    """Escribe solo los campos que están vacíos en p. Devuelve los campos escritos."""
    w = {}
    for k, v in vals.items():
        if is_empty(v):
            continue
        cur = p[k]
        if hasattr(cur, 'id'):
            cur = cur.id
        if is_empty(cur):
            w[k] = v
    if w:
        ks = list(w)
        p.write(w)
        chg()
        for k in ks:
            cnt['campo_rellenado_' + k] += 1
    return w


def conflicts(p, x, group, label):
    """Diferencias entre un dato de Odoo no vacío y el de Sage (no se escribe nada)."""
    def diff(campo, odoo, sage, same):
        if odoo and sage and not same:
            cnt['conflictos'] += 1
            cnt['conflicto_' + campo] += 1
            log('conflicto', x['rol'], label, campo, sage=sage[:80], odoo=str(odoo)[:80])
    diff('nombre', p.name, x['nombre'], sim(p.name, x['nombre']) >= 0.5)
    if x['email']:
        ems = {e.strip().lower() for e in re.split(r'[;,\s]+', p.email or '') if e}
        sag = {e.strip().lower() for e in re.split(r'[;,\s]+', x['email']) if e}
        diff('email', p.email, x['email'], not ems or bool(ems & sag))
    if x['cp'] and p.zip:
        diff('cp', p.zip, x['cp'], flat(p.zip) == flat(x['cp']))
    if x['pob'] and p.city:
        diff('poblacion', p.city, x['pob'], sim(p.city, x['pob']) >= 0.6)
    if x['dir'] and p.street:
        diff('direccion', p.street, x['dir'], sim(p.street, x['dir']) >= 0.5)


created_markers = []
for key, group in groups.items():
    group = sorted(group, key=lambda x: (RORD[x['rol']], x['codigo']))
    maestro = max(group, key=lambda x: (comp_score(x), -RORD[x['rol']]))
    codes = ','.join(x['codigo'] for x in group)
    roles = {x['rol'] for x in group}
    nif = maestro['nif']
    try:
        with env.cr.savepoint():
            # ---- emparejamiento
            p = None
            via = ''
            for x in group:
                p = xid_get(xid_name(x['rol'], x['codigo']))
                if p:
                    via = 'xmlid'
                    break
            if not p and nif:
                cands = by_vat.get(vat_key(nif), [])
                act = [c for c in cands if c.active]
                if len(act) > 1:
                    cnt['conflictos'] += 1
                    cnt['conflicto_nif_duplicado_preexistente'] += 1
                    log('conflicto', maestro['rol'], codes, 'nif_duplicado_preexistente',
                        odoo=','.join(str(c.id) for c in act),
                        nota='Hay varios contactos activos con el mismo NIF en Odoo; se enlaza al de menor id y no se fusiona')
                if act:
                    p = min(act, key=lambda c: c.id)
                    via = 'nif'
                elif cands:
                    p = min(cands, key=lambda c: c.id)
                    via = 'nif_inactivo'
                    cnt['emparejados_inactivo'] += 1
                    if REACTIVATE:
                        Partner.browse(p.id).write({'active': True})
                        chg()
                        cnt['reactivados'] += 1
                        log('reactivado', maestro['rol'], codes, 'active', odoo='archivado', sage='activo',
                            nota=f'partner {p.id}: existía archivado con ese NIF y sale en Sage')
                    else:
                        log('aviso', maestro['rol'], codes, 'emparejado_archivado', nota=f'partner {p.id} sigue archivado')
            p = Partner.browse(p.id) if p else p     # contexto sin validación de VAT (hay NIF antiguos no válidos)
            # ---- datos
            pais = find_country(maestro) or find_country(group[0])
            if not pais:
                pais = next((find_country(x) for x in group if find_country(x)), None)
            st = find_state(first(group, 'prov')) if pais == spain else None
            es_cif = bool(nif) and bool(re.match(r'^[ABCDEFGHJNPQRSUVW]', nif))
            vat = nif
            vals = dict(street=first(group, 'dir'), zip=first(group, 'cp'), city=first(group, 'pob'),
                        email=first(group, 'email'), phone=first(group, 'tel'), website=first(group, 'web'),
                        comercial=first(group, 'comercial'))
            if pais:
                vals['country_id'] = pais.id
            if st:
                vals['state_id'] = st.id
            if REF_FIELD:
                if REF_MODE == 'all':
                    vals[REF_FIELD] = ' / '.join(x['codigo'] for x in group)
                else:
                    vals[REF_FIELD] = group[0]['codigo']
            if 'comercial' in vals and 'comercial' not in env['res.partner']._fields:
                vals.pop('comercial')
            if 'website' in vals and vals['website'] and not re.match(r'^https?://', vals['website']):
                vals['website'] = 'http://' + vals['website']
            creado = False
            if not p:
                cv = {k: v for k, v in vals.items() if v}
                cv.update(name=maestro['nombre'], company_id=False, is_company=es_cif or not nif,
                          customer_rank=1 if 'cliente' in roles else 0,
                          supplier_rank=1 if roles & {'proveedor', 'acreedor'} else 0)
                if vat:
                    cv['vat'] = vat
                p = Partner.create(cv)
                chg()
                creado = True
                cnt['creados'] += 1
                cnt['creados_' + '+'.join(sorted(roles, key=RORD.get))] += 1
                log('creado', '+'.join(sorted(roles, key=RORD.get)), codes, nota=f'partner {p.id}')
                if nif:
                    by_vat[vat_key(nif)].append(p)
            else:
                cnt['emparejados'] += 1
                cnt['emparejados_via_' + via] += 1
                cnt['emparejados_' + '+'.join(sorted(roles, key=RORD.get))] += 1
                conflicts(p, maestro, group, codes)
                w = fill(p, vals, codes, maestro['rol'])
                if not p.vat and vat:
                    try:
                        with env.cr.savepoint():
                            p.write({'vat': vat})
                        chg()
                        cnt['campo_rellenado_vat'] += 1
                    except Exception as e:
                        cnt['vat_rechazado_por_odoo'] += 1
                        log('conflicto', maestro['rol'], codes, 'vat_rechazado', sage='(NIF Sage)', nota=str(e)[:100])
                rk = {}
                if 'cliente' in roles and not p.customer_rank:
                    rk['customer_rank'] = 1
                if roles & {'proveedor', 'acreedor'} and not p.supplier_rank:
                    rk['supplier_rank'] = 1
                if rk:
                    p.write(rk)
                    chg()
                    cnt['rank_actualizado'] += 1
                if via == 'nif':
                    log('emparejado', '+'.join(sorted(roles, key=RORD.get)), codes, nota=f'por NIF con partner {p.id}')
            if creado and p.vat != vat and vat:
                cnt['vat_normalizado_por_odoo'] += 1
            # ---- xmlid de cada cuenta Sage del grupo
            for x in group:
                xid_set(xid_name(x['rol'], x['codigo']), p)
            if creado:
                Data.create({'module': MOD, 'name': f'{CIA}_creado_{maestro["codigo"]}', 'model': 'res.partner',
                             'res_id': p.id, 'noupdate': True})
                chg()
            # ---- propiedades por compañía
            cli = next((x for x in group if x['rol'] == 'cliente' and x['pago']), None)
            prv = next((x for x in group if x['rol'] != 'cliente' and x['pago']), None)
            tipo = next((x['tipo'] for x in group if x['tipo']), '')
            # ---- posición fiscal propuesta por 'Tipo iva' de Sage (tabla mapping/tipo_iva_posicion_fiscal.csv)
            tiva = next((x['tipo_iva'] for x in sorted(group, key=lambda y: RORD[y['rol']]) if x['tipo_iva']), '')
            zona, regla = regla_fp(dict(maestro, tipo_iva=tiva), pais) if FP_RULES else ('', None)
            fp_name = (regla or {}).get('posicion_fiscal', '')
            if FP_RULES and tiva == '6':
                fp_prop.append([codes, maestro['rol'], tiva, zona, pais.code if pais else '', maestro['nif'][:2],
                                fp_name or '(sin asignación)', (regla or {}).get('orden', '')])
                cnt['iva6_' + zona] += 1
            for c in companies:
                pc = p.with_company(c)
                w = {}
                # posición fiscal
                pos = FP[c.id].get(tipo)
                pos_iva = fp(fp_name, c.id) if fp_name and FP_APPLY else None
                if pos_iva and not pos and not pc.property_account_position_id:
                    pos = pos_iva
                if pos and not pc.property_account_position_id:
                    w['property_account_position_id'] = pos.id
                    cnt['pos_fiscal_asignada'] += 1
                elif pos and pc.property_account_position_id and pc.property_account_position_id != pos:
                    cnt['conflictos'] += 1
                    cnt['conflicto_posicion_fiscal'] += 1
                    log('conflicto', 'proveedor', codes, 'posicion_fiscal',
                        sage=pos.name, odoo=pc.property_account_position_id.name, nota=f'compañía {c.id}')
                # plazos y modos
                for rec, ptfield, modefield, sent in ((cli, 'property_payment_term_id', 'customer_payment_mode_id', 'in'),
                                                     (prv, 'property_supplier_payment_term_id', 'supplier_payment_mode_id', 'out')):
                    if not rec:
                        continue
                    term = TERM_BY_CODE.get(rec['pago'])
                    if not term:
                        if c.id == COMP_IDS[0]:
                            cnt['forma_pago_sin_plazo_' + rec['pago']] += 1
                        continue
                    cur = pc[ptfield]
                    if not cur:
                        w[ptfield] = term.id
                        cnt['plazo_asignado'] += 1
                    elif cur != term:
                        cnt['conflictos'] += 1
                        cnt['conflicto_plazo'] += 1
                        log('conflicto', rec['rol'], codes, ptfield, sage=term.name, odoo=cur.name, nota=f'compañía {c.id}')
                    mname = MODE_OF_CODE.get(rec['pago'])
                    mode = MODES.get((c.id, mname, sent)) if (HAS_MODE and mname) else None
                    if mode and not pc[modefield]:
                        w[modefield] = mode.id
                        cnt['modo_pago_asignado'] += 1
                if w:
                    pc.write(w)
                    chg()
            # ---- retención: etiqueta (Odoo no tiene retención por defecto en el contacto)
            rets = [x for x in group if x['ret'] and x['rol'] != 'cliente']
            if rets:
                nm = f"{TAG_PREFIX} {rets[0]['ret_nom'].title() or ''} {rets[0]['ret_pct']}%".replace('  ', ' ').strip()
                tag = env['res.partner.category'].search([('name', '=', nm)], limit=1)
                if not tag:
                    tag = env['res.partner.category'].create({'name': nm})
                    chg()
                    cnt['etiquetas_retencion_creadas'] += 1
                if tag not in p.category_id:
                    p.write({'category_id': [(4, tag.id)]})
                    chg()
                    cnt['retencion_marcada'] += 1
            # ---- 349 (informativo: Odoo no tiene marca en el contacto, la da la posición fiscal)
            for x in group:
                if x['x349'] == 'No' and x['rol'] != 'cliente':
                    cnt['349_incluir_en_ficha_sage'] += 1
                    break
            # ---- IBAN
            seen = set()
            for x in group:
                if not x['iban'] or x['iban'] in seen:
                    continue
                seen.add(x['iban'])
                ok = iban_ok(x['iban'])
                if ok is False:
                    cnt['iban_invalidos'] += 1
                    log('dudoso', x['rol'], x['codigo'], 'iban_invalido', nota='IBAN no válido (schwifty); no se carga')
                    continue
                acc = ok or x['iban']
                if any(re.sub(r'\s', '', b.acc_number or '').upper() == acc for b in p.bank_ids):
                    cnt['iban_ya_existente'] += 1
                    continue
                b = Bank.create({'partner_id': p.id, 'acc_number': acc, 'company_id': False})
                chg()
                cnt['bancos_creados'] += 1
                xid_set(f'{CIA}_banco_{x["codigo"]}', b)
    except Exception as e:  # un grupo con error no debe tumbar el resto
        cnt['errores'] += 1
        log('error', '', codes, 'excepcion', nota=str(e)[:200])

# ------------------------------------------------------------------ archivar creados que ya no salen
vivos = {xid_name(x['rol'], x['codigo']) for x in migrar}
for d in Data.search([('module', '=', MOD), ('model', '=', 'res.partner'), ('name', '=like', f'{CIA}_creado_%')]):
    p = env['res.partner'].browse(d.res_id)
    if not p.exists() or not p.active:
        continue
    mine = Data.search([('module', '=', MOD), ('model', '=', 'res.partner'), ('res_id', '=', p.id),
                        ('name', '=like', f'{CIA}_%'), ('name', 'not like', f'{CIA}_creado_%')])
    if mine and not any(m.name in vivos for m in mine):
        p.write({'active': False})
        chg()
        cnt['archivados'] += 1
        log('archivado', '', d.name, nota=f'partner {p.id}: sus cuentas ya no salen en el export')

# ------------------------------------------------------------------ comprobaciones
dups_despues = dup_nif()
nuevos = {k for k in dups_despues if k not in dups_antes or dups_despues[k] > dups_antes[k]}
cnt['dup_nif_activos_despues'] = len(dups_despues)
cnt['dup_nif_activos_introducidos'] = len(nuevos)
for k in sorted(nuevos):
    log('error', '', '', 'dup_nif_introducido', nota=f'{k[:3]}… x{dups_despues[k]}')
n_partners = env['res.partner'].with_context(active_test=False).search_count([])
cnt['contactos_total_despues'] = n_partners

# ------------------------------------------------------------------ informes
with open(os.path.join(OUT, 'detalle.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    w = csv.writer(fh, delimiter=';')
    w.writerow(['accion', 'rol', 'codigos_sage', 'campo', 'valor_sage', 'valor_odoo', 'nota'])
    w.writerows(detail)

# xlsx para Jorge (solo lo que tiene que decidir él; sin datos de Odoo)
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402

nif_by_code = {x['codigo']: x['nif_raw'] for x in recs}
name_by_code = {x['codigo']: x['nombre'] for x in recs}
rol_by_code = {x['codigo']: x['rol'] for x in recs}
mig_codes = {x['codigo'] for x in migrar}
SHEETS = collections.OrderedDict([
    ('NIF erróneos', ['NIF con dígito de control incorrecto', 'NIF formato no reconocido', 'NIF placeholder']),
    ('Sin NIF', ['Sin NIF']),
    ('Mismo NIF nombre distinto', ['Mismo NIF, nombre distinto']),
    ('Mismo nombre NIF distinto', ['Mismo nombre, NIF distinto']),
])
QUE = {
    'NIF con dígito de control incorrecto': 'Revisar la letra/dígito de control: ¿NIF mal grabado?',
    'NIF formato no reconocido': 'Ni NIF/CIF/NIE español ni VAT UE con prefijo: confirmar el identificador',
    'NIF placeholder': 'NIF de relleno: facilitar el real',
    'Sin NIF': 'Facilitar el NIF (o indicar que es un tercero genérico/varios)',
    'Mismo NIF, nombre distinto': '¿Es el mismo tercero? Si sí, se unirán; si no, corregir el NIF',
    'Mismo nombre, NIF distinto': 'Posible duplicado con NIF mal grabado: ¿cuál es el correcto?',
}
wbx = Workbook()
ws0 = wbx.active
ws0.title = 'Resumen'
rows_by_sheet = {}
for sname, types in SHEETS.items():
    rr = []
    for r in dudas_rows:
        if r[0] in types and r[2] == 'RMS-ET-RJB':
            c = str(r[3]).strip()
            rr.append([r[0], c, rol_by_code.get(c, r[4]), name_by_code.get(c, r[5]), nif_by_code.get(c, r[1]),
                       'No migrado (pendiente de su respuesta)' if c not in mig_codes else 'Migrado',
                       QUE.get(r[0], '')])
    rows_by_sheet[sname] = rr
inv = [d for d in detail if d[3] == 'iban_invalido']
rows_by_sheet['IBAN inválidos'] = [['IBAN inválido', d[2], d[1], name_by_code.get(d[2], ''), nif_by_code.get(d[2], ''),
                                    'Contacto migrado sin ese IBAN', 'IBAN no válido: facilitar el correcto'] for d in inv]
exc_rows = [[x['codigo'], x['rol'], x['nombre'], x['nif_raw'], 'Marcada "NO USAR" en Sage', 'No se migra'] for x in recs
            if x['nousar'] or x['codigo'] in excluir]
HEAD = ['Tipo de duda', 'Código Sage', 'Rol', 'Nombre', 'NIF', 'Estado en la prueba de importación', 'Qué hay que decidir']
resumen = [['Dudas de terceros para Jorge (RMS-ET-RJB, Sage 19/11/2026)', ''],
           ['Terceros 40x/41x/43x en el plan', cnt['terceros_plan']],
           ['"NO USAR" (no se migran, lista en la hoja "NO USAR")', cnt['excluidos_no_usar']],
           ['Bloqueados por dudas (no se migran hasta que se resuelvan)', cnt['bloqueados_dudas']],
           ['Cuentas a migrar', cnt['a_migrar']]]
resumen += [['  ' + s + ' (filas)', len(r)] for s, r in rows_by_sheet.items()]
resumen += [['Tipos de duda que bloquean (configurable)', ' | '.join(sorted(BLOCK)) or '(ninguno)']]
for r in resumen:
    ws0.append(r)
ws0['A1'].font = Font(bold=True)
ws0.column_dimensions['A'].width = 70
ws0.column_dimensions['B'].width = 60


def sheet(ws, head, rows, widths):
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='305496')
        c.alignment = Alignment(wrap_text=True, vertical='top')
    for r in rows:
        ws.append(r)
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    for i, wd in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = wd


W = [32, 12, 10, 45, 16, 38, 70]
for s, r in rows_by_sheet.items():
    sheet(wbx.create_sheet(s), HEAD, sorted(r, key=lambda z: (z[0], z[4], z[1])), W)
sheet(wbx.create_sheet('NO USAR'), ['Código Sage', 'Rol', 'Nombre', 'NIF', 'Motivo', 'Estado'], exc_rows, [12, 10, 45, 16, 30, 16])
wbx.save(os.path.join(OUT, 'dudas_jorge.xlsx'))
with open(os.path.join(OUT, 'posiciones_fiscales_propuesta.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    csv.writer(fh).writerows([['codigos_sage', 'rol', 'tipo_iva', 'zona', 'pais', 'prefijo_nif', 'posicion_fiscal_propuesta',
                               'regla_orden']] + fp_prop)

# ------------------------------------------------------------------ salida
print('RESULT cambios=%d' % changes[0])
for k in sorted(cnt):
    print('COUNT %s=%d' % (k, cnt[k]))
print('DETAIL %s (%d líneas)' % (os.path.join(OUT, 'detalle.csv'), len(detail)))
if APPLY:
    env.cr.commit()
    print('COMMITTED')
else:
    env.cr.rollback()
    print('ROLLBACK (simulación; APPLY=1 para aplicar)')
