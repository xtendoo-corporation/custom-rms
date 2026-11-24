"""B4 · Terceros Sage (RMS-ET-RJB) -> res.partner compartidos (Odoo 19). Idempotente, nunca borra.

Se ejecuta con `odoo shell -d BD < partners.py` (ver run_partners.sh). Sin APPLY=1 simula y hace rollback.

Qué hace
  * Lee las subcuentas de proveedor (400) y acreedor (410) del plan de cuentas, más la ficha de proveedor
    (IBAN, país, tipo, retención, forma de pago) si existe. Quedan fuera de alcance los clientes (430/431:
    ya están en Odoo; solo sus NIF se usan para decir qué coincidencias con contactos existentes son
    clientes) y las demás 40x/41x (efectos, anticipos, provisiones…), que no son terceros.
  * Respeta B2 (calidad_terceros.xlsx): hoja `excluir` (NO USAR) no se migra; los terceros de la hoja
    `dudas` cuyo tipo esté en SAGE_BLOCK tampoco (van al informe para Jorge).
  * Une por NIF normalizado (una ficha = proveedor + acreedor) y EMPAREJA con CUALQUIER contacto
    existente (xmlid previo > NIF; sea cliente o no, activo o archivado). No crea duplicados. Solo rellena campos vacíos: nunca pisa un dato
    de Odoo; las diferencias van al informe como conflicto.
  * Contactos compartidos (company_id vacío). xmlid por cuenta Sage: sage_mig.rmsetrjb_<proveedor|acreedor>_<código>.
  * Informes: coincidencias con contactos que ya son cliente, y propuesta (sin aplicar) de emparejar por
    nombre normalizado los terceros sin NIF (`propuesta_emparejar_por_nombre.csv`).
  * Propiedades por compañía (posición fiscal, plazo, modo de pago), IBAN (res.partner.bank, validado con
    schwifty), código Sage en `ref`, etiqueta de retención IRPF.
  * Nunca borra. Si un contacto CREADO por la migración deja de salir en el export, se archiva.

Variables de entorno
  SAGE_PLAN      CSV normalizado del plan de cuentas (obligatoria)
  SAGE_PROV      CSV normalizado de proveedores (ficha: IBAN, forma de pago…); opcional salvo en RMS-ET-RJB
  SAGE_ORIGIN    etiqueta del origen (defecto 'RMS-ET-RJB'; p.ej. 'MEYER SOUND ESPAÑA'): filtra B2 y rotula los informes
  SAGE_CIA       clave del xmlid sage_mig.<CIA>_<rol>_<código> (defecto 'rmsetrjb'; sociedades solo contabilidad: meyer, echeck, esama, ata, pyme)
  SAGE_QUALITY   b2 (defecto para RMS-ET-RJB: usa SAGE_CALIDAD) | builtin (defecto para el resto: calcula las dudas aquí: sin NIF,
                 placeholder, dígito de control, formato, mismo NIF/nombre distinto, mismo nombre/NIF distinto)
  SAGE_CALIDAD   calidad_terceros.xlsx de B2 (obligatoria solo con SAGE_QUALITY=b2)
  SAGE_TERMS     mapeo_formas_pago.csv de B5 (obligatoria para plazos)
  SAGE_COMPANIES ids de compañía para las propiedades, p.ej. '1,2,3' (defecto)
  SAGE_REF_FIELD campo donde va el código Sage principal (defecto 'ref'; '' = no guardarlo)
  SAGE_REF_MODE  principal (defecto: proveedor > acreedor, el menor código) | all (todos, separados por ' / ')
  SAGE_BLOCK     tipos de duda que bloquean la migración, separados por '|' (defecto '' = ninguno: las dudas NO bloquean,
                 se importan igualmente y salen en avisos.csv y como nota en el contacto)
  SAGE_REACTIVATE 0 (defecto): un contacto archivado que empareja por NIF con un tercero de Sage se enlaza y SIGUE ARCHIVADO; 1 = se reactiva
  SAGE_AVISOS    mapeo/mapeo_avisos_jorge.csv (decisiones de Jorge/Dani sobre los avisos; ver avisos_mapeo.py). Opcional: sin él no cambia nada.
                 Por cuenta (origen, código, rol), con precedencia eliminar > dejar_sin_cif > cargar_sin_cif > volver_a_cargar > cif_ok:
                 eliminar = no se importa · dejar_sin_cif = sin NIF y sin IBAN · cargar_sin_cif = sin NIF · volver_a_cargar / cif_ok = NIF del
                 mapeo (sin validar en la carga; los que Odoo rechazaría van a avisos_fallos_nif.csv) · en avisos de «mismo NIF/nombre» con
                 cif_ok o consulta (los dos son correctos / no veo el duplicado) las cuentas se mantienen SEPARADAS aunque compartan NIF.
                 Sale avisos_cambios.csv (simulado con APPLY!=1 = cambios previstos). Las cuentas resueltas no vuelven a salir en avisos.csv.
  SAGE_PAISES_NIF mapeo/paises_por_nif.csv (nif;pais;nota): país FORZADO para todos los terceros con ese NIF (también los que ya existen
                 en Odoo con ese NIF). Se aplica antes que el país de la ficha o el prefijo del NIF. Los NIF que Odoo rechaza con ese país
                 se cargan igualmente y salen en avisos_fallos_nif.csv.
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
PROV = os.environ.get('SAGE_PROV', '')
ORIGIN = os.environ.get('SAGE_ORIGIN', 'RMS-ET-RJB')      # etiqueta del origen en B2 y en los informes
CIA = os.environ.get('SAGE_CIA', 'rmsetrjb')               # clave del xmlid sage_mig.<CIA>_<rol>_<código>
QUALITY = os.environ.get('SAGE_QUALITY', 'b2' if ORIGIN == 'RMS-ET-RJB' else 'builtin')
CALIDAD = os.environ.get('SAGE_CALIDAD', '')
assert QUALITY in ('b2', 'builtin') and (QUALITY == 'builtin' or CALIDAD)
TERMS = os.environ.get('SAGE_TERMS', '')
COMP_IDS = [int(x) for x in os.environ.get('SAGE_COMPANIES', '1,2,3').split(',') if x]
REF_FIELD = os.environ.get('SAGE_REF_FIELD', 'ref')
REF_MODE = os.environ.get('SAGE_REF_MODE', 'principal')
OUT = os.environ.get('SAGE_OUT', '/tmp/b4_out')
DEFAULT_BLOCK = ''      # regla de Dani: se importa todo lo que pasa el cliente; las dudas son avisos informativos
BLOCK = {x for x in os.environ.get('SAGE_BLOCK', DEFAULT_BLOCK).split('|') if x}
REACTIVATE = os.environ.get('SAGE_REACTIVATE', '0') == '1'
AVISOS = os.environ.get('SAGE_AVISOS', '')
PAISES_NIF = os.environ.get('SAGE_PAISES_NIF', '')
assert REF_MODE in ('principal', 'all')
os.makedirs(OUT, exist_ok=True)

MOD = 'sage_mig'
ROLES = {'400': 'proveedor', '410': 'acreedor'}
RORD = {'proveedor': 0, 'acreedor': 1}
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
ph = [r for r in csv.reader(open(PROV, encoding='utf-8', newline=''), delimiter=';') if r] if PROV and os.path.exists(PROV) else [[]]
PH = {c: i for i, c in enumerate(ph[0])}
ficha = {r[0].strip(): r for r in ph[1:] if len(r) == len(ph[0])}
# columnas duplicadas por nombre en la ficha (Nombre, Dirección, Email...): se usan índices fijos
I = dict(nombre=1, comercial=2, cp=3, pob=4, prov=5, cif=6, email=7, banco=8, dir=9, iban=10, cuenta=11, tel=12,
         pais=16, tipo=23, dir2=26, cp2=27, pob2=28, prov2=29, email2=31, pago=33, ret=46, ret_cod=47, ret_nom=48,
         ret_pct=49, web=58)


def fv(r, k):
    return (r[I[k]] if r and len(r) > I[k] else '').strip()


import openpyxl  # noqa: E402  (disponible en el contenedor de Odoo)

excluir = set()
dudas = collections.defaultdict(set)       # código -> tipos de duda
dudas_rows = []
if QUALITY == 'b2':
    wb = openpyxl.load_workbook(CALIDAD, read_only=True)
    for r in list(wb['excluir'].iter_rows(values_only=True))[1:]:
        if r[0] == ORIGIN:
            excluir.add(str(r[1]).strip())
    for r in list(wb['dudas'].iter_rows(values_only=True))[1:]:
        dudas_rows.append(r)
        if r[2] == ORIGIN:
            dudas[str(r[3]).strip()].add(r[0])

# ------------------------------------------------------------------ terceros
recs = []
nifs_cliente = set()          # NIF de los clientes de Sage (430/431), solo para clasificar coincidencias
cnt['filas_plan'] = len(plan_rows)
for r in plan_rows:
    c = r['Código'].strip()
    rol = ROLES.get(c[:3])
    if not rol:
        if c[:2] == '43':
            cnt['fuera_alcance_cliente'] += 1          # clientes: ya están en Odoo
            if nn(r['Nif']):
                nifs_cliente.add(vat_key(r['Nif']))
        elif c[:2] in ('40', '41'):
            cnt['fuera_alcance_otras_40_41'] += 1      # efectos, anticipos, provisiones…
        else:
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
               ficha=bool(f), debe=num(r['Debe']), haber=num(r['Haber']))
    rec['nousar'] = 'NO USAR' in r['Nombre'].upper()
    recs.append(rec)
cnt['terceros_plan'] = len(recs)
cnt.update({'terceros_' + k: v for k, v in collections.Counter(x['rol'] for x in recs).items()})

def check_es(n):       # mismo criterio que B2: True/False si es patrón español, None si no lo es
    L = 'TRWAGMYFPDXBNJZSQVHLCKE'
    if re.fullmatch(r'\d{8}[A-Z]', n):
        return L[int(n[:8]) % 23] == n[8]
    if re.fullmatch(r'[XYZ]\d{7}[A-Z]', n):
        return L[int(str('XYZ'.index(n[0])) + n[1:8]) % 23] == n[8]
    if re.fullmatch(r'[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]', n):
        d = n[1:8]
        a = sum(int(d[i]) for i in (1, 3, 5))
        b = sum(sum(divmod(2 * int(d[i]), 10)) for i in (0, 2, 4, 6))
        c = (10 - (a + b) % 10) % 10
        return n[8] in (str(c), 'JABCDEFGHI'[c])
    return None


if QUALITY == 'builtin':      # calidad propia para orígenes que B2 no cubre (sociedades solo contabilidad)
    PLACE = re.compile(r'^(0+|9+|1+|X+|0*1?2?3?4?5?6?7?8?9?)$')
    usables = [x for x in recs if not x['nousar']]
    for x in usables:
        t = None
        if not x['nif']:
            t, q = 'Sin NIF', 'Pedir NIF a Jorge o decidir si es genérico/varios'
        elif PLACE.match(x['nif']):
            t, q = 'NIF placeholder', 'NIF no real (relleno)'
        else:
            ok = check_es(x['nif'])
            if ok is False:
                t, q = 'NIF con dígito de control incorrecto', 'Formato español pero la letra/dígito de control no cuadra'
            elif ok is None and not re.match(r'^[A-Z]{2}', x['nif']):
                t, q = 'NIF formato no reconocido', 'Ni NIF/CIF/NIE español ni VAT UE con prefijo'
        if t:
            dudas[x['codigo']].add(t)
            dudas_rows.append([t, x['nif'], ORIGIN, x['codigo'], x['rol'], x['nombre'], q])
    by_nif = collections.defaultdict(list)
    by_nom = collections.defaultdict(list)
    for x in usables:
        if x['nif'] and not PLACE.match(x['nif']):
            by_nif[x['nif']].append(x)
        if nkey(x['nombre']):
            by_nom[nkey(x['nombre'])].append(x)
    for g in by_nif.values():
        if len({nkey(x['nombre']) for x in g}) > 1 and min(sim(a['nombre'], b['nombre']) for a in g for b in g) < 0.5:
            for x in g:
                dudas[x['codigo']].add('Mismo NIF, nombre distinto')
                dudas_rows.append(['Mismo NIF, nombre distinto', x['nif'], ORIGIN, x['codigo'], x['rol'], x['nombre'], ''])
    for g in by_nom.values():
        if len({x['nif'] for x in g if x['nif']}) > 1:
            for x in g:
                dudas[x['codigo']].add('Mismo nombre, NIF distinto')
                dudas_rows.append(['Mismo nombre, NIF distinto', x['nif'], ORIGIN, x['codigo'], x['rol'], x['nombre'], ''])

# ------------------------------------------------------------------ mapeo de avisos (decisiones de Jorge/Dani)
AV_PREC = ['eliminar', 'dejar_sin_cif', 'cargar_sin_cif', 'volver_a_cargar', 'cif_ok', 'los_dos_correctos', 'no_veo_duplicado']
AV_SEPARAR_TIPOS = ('Mismo NIF, nombre distinto', 'Mismo nombre, NIF distinto')
av_rows = collections.defaultdict(list)
if AVISOS and os.path.exists(AVISOS):
    for r in csv.DictReader(open(AVISOS, encoding='utf-8-sig', newline=''), delimiter=';'):
        if r['origen'] == ORIGIN:
            av_rows[(r['codigo_sage'], r['rol'])].append(r)
by_key = {(x['codigo'], x['rol']): x for x in recs}
av_sin_cuenta = []
for k, rows in av_rows.items():
    x = by_key.get(k)
    if not x:
        av_sin_cuenta.append((k, rows))
        continue
    accs = sorted({r['accion'] for r in rows}, key=AV_PREC.index)
    acc = accs[0]
    win = next(r for r in rows if r['accion'] == acc)
    notas = []
    if len(accs) > 1:
        notas.append('varios avisos con acciones distintas (%s): se aplica %s' % (', '.join(accs), acc))
    x['av'] = dict(accion=acc, tipos=sorted({r['tipo_aviso'] for r in rows}), jorge=sorted({r['accion_jorge'] for r in rows}),
                   nif_cargar=win['nif_a_cargar'], notas=notas,
                   separar=any(r['accion'] in ('cif_ok', 'los_dos_correctos', 'no_veo_duplicado') and r['tipo_aviso'] in AV_SEPARAR_TIPOS
                               for r in rows))
    for r in rows:
        if r['nota_normalizacion']:
            notas.append(r['nota_normalizacion'])
        if r['accion'] == 'eliminar' and r['nif_original'] != r['nif_revisado']:
            notas.append('Jorge corrige el NIF (%s -> %s) pero pide eliminar: se sigue eliminar' % (r['nif_original'], r['nif_revisado']))
    x['nif_sage'] = x['nif']
    if acc in ('dejar_sin_cif', 'cargar_sin_cif'):
        if acc == 'dejar_sin_cif' and x['nif']:
            notas.append('Sage trae NIF pero la decisión es cargarlo sin NIF')
        x['nif'] = ''
        if acc == 'dejar_sin_cif':
            if x['iban']:
                cnt['iban_omitido_jorge'] += 1
            x['iban'] = ''
    elif acc in ('volver_a_cargar', 'cif_ok'):
        x['nif'] = nn(win['nif_a_cargar'])
        if not x['nif']:
            notas.append('la acción pide cargar con NIF pero el mapeo no lo trae: sin NIF')
    x['av']['resuelto'] = True
    cnt['avisos_mapeados_cuentas'] += 1
    cnt['avisos_accion_' + acc] += 1
cnt['avisos_mapeados_sin_cuenta'] = len(av_sin_cuenta)

migrar = []
for x in recs:
    if x.get('av', {}).get('accion') == 'eliminar':
        cnt['omitidos_jorge'] += 1
        log('omitido_jorge', x['rol'], x['codigo'], 'eliminar', nota='Jorge: «Eliminar, no importar»')
        x['res'] = 'omitido'
        continue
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
    x['nif_falso'] = bool(x['nif']) and 'NIF placeholder' in dudas.get(x['codigo'], set())
    if x['nif_falso']:       # NIF de relleno: no se une con otras cuentas ni se busca/carga como NIF real
        x['nif_raw_orig'] = x['nif']
        x['nif'] = ''
    key = ('nif', x['nif']) if x['nif'] and not x.get('av', {}).get('separar') else ('cod', x['codigo'])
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


PAIS_NIF = {}        # vat_key(nif) -> res.country (país forzado por NIF)
if PAISES_NIF and os.path.exists(PAISES_NIF):
    for r in csv.DictReader(open(PAISES_NIF, encoding='utf-8-sig'), delimiter=';'):
        c = countries.get(r['pais'].strip().lower())
        assert c, 'país desconocido en paises_por_nif: %s' % r['pais']
        PAIS_NIF[vat_key(r['nif'])] = c


def find_country(x):
    if x['nif'] and vat_key(x['nif']) in PAIS_NIF:
        return PAIS_NIF[vat_key(x['nif'])]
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
    env.cr.execute("""select regexp_replace(regexp_replace(upper(vat),'[^A-Z0-9]','','g'),'^ES([0-9A-Z]{9})$','\\1') v,
                             coalesce(company_id, 0), count(*)
                      from res_partner where active and parent_id is null and vat is not null and vat<>''
                      group by 1, 2 having count(*)>1""")
    return {(v, co): n for v, co, n in env.cr.fetchall()}     # duplicados dentro de la misma compañía (o de los compartidos)


dups_antes = dup_nif()
cnt['dup_nif_activos_antes'] = len(dups_antes)

# Sociedades de solo contabilidad: contactos PROPIOS de su compañía (no se unen por NIF con los compartidos del grupo ni con otras sociedades)
SOC_CO = None
if CIA != 'rmsetrjb':
    _d = Data.search([('module', '=', MOD), ('name', '=', 'company_' + CIA), ('model', '=', 'res.company')], limit=1)
    SOC_CO = _d.res_id if _d else None
    if not SOC_CO:
        raise Exception('no existe sage_mig.company_%s: ejecuta antes run_companies.sh' % CIA)

# contactos ya reclamados por alguna cuenta Sage (para no unir las cuentas que Jorge mantiene separadas)
claimed = {d.res_id for d in Data.search([('module', '=', MOD), ('model', '=', 'res.partner'), '|',
                                          ('name', '=like', '%_proveedor_%'), ('name', '=like', '%_acreedor_%')])}

# índice de contactos existentes por NIF (solo raíz)
by_vat = collections.defaultdict(list)
for p in env['res.partner'].with_context(active_test=False).search([('parent_id', '=', False), ('vat', '!=', False)]):
    if SOC_CO is None or p.company_id.id == SOC_CO:
        by_vat[vat_key(p.vat)].append(p)

# contactos que ya son cliente (customer_rank>0, facturas de cliente o NIF de un cliente 430/431 de Sage) y los creados por esta migración
env.cr.execute("select distinct commercial_partner_id from account_move where move_type in ('out_invoice','out_refund') "
               "and commercial_partner_id is not null")
con_facturas = {r[0] for r in env.cr.fetchall()}
creados_mig = {d.res_id for d in Data.search([('module', '=', MOD), ('model', '=', 'res.partner'),
                                              ('name', '=like', '%_creado_%')])}


def es_cliente(p):
    return p.customer_rank > 0 or p.id in con_facturas or vat_key(p.vat) in nifs_cliente


# ------------------------------------------------------------------ propuesta de emparejado por nombre (sin NIF; NO se aplica)
by_name = collections.defaultdict(list)
for p in env['res.partner'].with_context(active_test=False).search([('parent_id', '=', False)]):
    if len(nkey(p.name)) >= 4:
        by_name[nkey(p.name)].append(p)
sin_nif = [x for x in recs if not x['nif'] and not (x['nousar'] or x['codigo'] in excluir)]
prop_nombre = []
for x in sin_nif:
    for p in by_name.get(nkey(x['nombre']), []):
        prop_nombre.append([x['codigo'], x['rol'], x['nombre'], p.id, p.name, 'sí' if p.active else 'archivado',
                            'sí' if es_cliente(p) else 'no', 'nombre normalizado idéntico'])
cnt['sin_nif'] = len(sin_nif)
cnt['sin_nif_con_propuesta_nombre'] = len({r[0] for r in prop_nombre})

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


QUE = {
    'NIF con dígito de control incorrecto': 'Revisar la letra/dígito de control: ¿NIF mal grabado?',
    'NIF formato no reconocido': 'Ni NIF/CIF/NIE español ni VAT UE con prefijo: confirmar el identificador',
    'NIF placeholder': 'NIF de relleno: facilitar el real',
    'Sin NIF': 'Facilitar el NIF (o indicar que es un tercero genérico/varios)',
    'Mismo NIF, nombre distinto': '¿Es el mismo tercero? Si sí, se unirán; si no, corregir el NIF',
    'Mismo nombre, NIF distinto': 'Posible duplicado con NIF mal grabado: ¿cuál es el correcto?',
}
created_markers = []
avisos = []
vat_fallos = []
sep_vats = set()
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
                if any(x.get('av', {}).get('separar') for x in group):
                    cands = [c for c in cands if c.id not in claimed]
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
                cv.update(name=maestro['nombre'], company_id=SOC_CO or False, is_company=es_cif or not nif,
                          supplier_rank=1)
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
                if p.id not in creados_mig:       # contacto que ya existía antes de la migración
                    k = 'cliente' if es_cliente(p) else 'sin_mas'
                    cnt['previo_%s_grupos' % k] += 1
                    cnt['previo_%s_cuentas' % k] += len(group)
                    for x in group:
                        cnt['previo_%s_%s' % (k, x['rol'])] += 1
                    if k == 'cliente':
                        log('aviso', '+'.join(sorted(roles, key=RORD.get)), codes, 'coincide_con_cliente_existente',
                            nota=f'partner {p.id} ({via})')
                conflicts(p, maestro, group, codes)
                w = fill(p, vals, codes, maestro['rol'])
                if nif and vat_key(nif) in PAIS_NIF and p.country_id != PAIS_NIF[vat_key(nif)]:
                    p.write({'country_id': PAIS_NIF[vat_key(nif)].id})      # país forzado por NIF (mapeo/paises_por_nif.csv)
                    chg()
                    cnt['pais_forzado_por_nif'] += 1
                    log('pais_forzado', maestro['rol'], codes, 'country_id', sage=PAIS_NIF[vat_key(nif)].code, nota=f'partner {p.id}')
                if not p.vat and vat:
                    try:
                        with env.cr.savepoint():
                            p.write({'vat': vat})
                        chg()
                        cnt['campo_rellenado_vat'] += 1
                    except Exception as e:
                        cnt['vat_rechazado_por_odoo'] += 1
                        log('conflicto', maestro['rol'], codes, 'vat_rechazado', sage='(NIF Sage)', nota=str(e)[:100])
                if not p.supplier_rank:
                    p.write({'supplier_rank': 1})
                    chg()
                    cnt['rank_actualizado'] += 1
                if via == 'nif':
                    log('emparejado', '+'.join(sorted(roles, key=RORD.get)), codes, nota=f'por NIF con partner {p.id}')
            if creado and p.vat != vat and vat:
                cnt['vat_normalizado_por_odoo'] += 1
            # ---- xmlid de cada cuenta Sage del grupo
            for x in group:
                xid_set(xid_name(x['rol'], x['codigo']), p)
                claimed.add(p.id)
                x['res'] = 'creado' if creado else 'emparejado'
                x['partner'] = p.id
                x['vat_final'] = p.vat or ''
                av = x.get('av')
                if av and av['accion'] in ('volver_a_cargar', 'cif_ok') and x['nif']:
                    try:
                        with env.cr.savepoint():
                            p.with_context(no_vat_validation=False)._run_vat_checks(pais or env['res.country'], x['nif'], p.name, validation='error')
                    except Exception as e:
                        cnt['nif_rechazado_por_odoo_' + av['accion']] += 1
                        vat_fallos.append([ORIGIN, x['codigo'], x['rol'], x['nombre'], av['accion'], x['nif'],
                                           pais.code if pais else '', str(e).replace('\n', ' ')[:160]])
                if av and av['separar'] and x['nif']:
                    sep_vats.add(vat_key(x['nif']))
            if creado:
                Data.create({'module': MOD, 'name': f'{CIA}_creado_{maestro["codigo"]}', 'model': 'res.partner',
                             'res_id': p.id, 'noupdate': True})
                chg()
            # ---- propiedades por compañía
            prv = next((x for x in group if x['pago']), None)
            tipo = next((x['tipo'] for x in group if x['tipo']), '')
            for c in companies:
                pc = p.with_company(c)
                w = {}
                # posición fiscal
                pos = FP[c.id].get(tipo)
                if pos and not pc.property_account_position_id:
                    w['property_account_position_id'] = pos.id
                    cnt['pos_fiscal_asignada'] += 1
                elif pos and pc.property_account_position_id and pc.property_account_position_id != pos:
                    cnt['conflictos'] += 1
                    cnt['conflicto_posicion_fiscal'] += 1
                    log('conflicto', 'proveedor', codes, 'posicion_fiscal',
                        sage=pos.name, odoo=pc.property_account_position_id.name, nota=f'compañía {c.id}')
                # plazos y modos
                for rec, ptfield, modefield, sent in ((prv, 'property_supplier_payment_term_id', 'supplier_payment_mode_id', 'out'),):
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
            rets = [x for x in group if x['ret']]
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
            # ---- IBAN
            iban_malos = {}
            seen = set()
            for x in group:
                if not x['iban'] or x['iban'] in seen:
                    continue
                seen.add(x['iban'])
                ok = iban_ok(x['iban'])
                if ok is False:
                    cnt['iban_invalidos'] += 1
                    log('dudoso', x['rol'], x['codigo'], 'iban_invalido', nota='IBAN no válido (schwifty); no se carga')
                    iban_malos[x['codigo']] = x['iban']
                    continue
                acc = ok or x['iban']
                if any(re.sub(r'\s', '', b.acc_number or '').upper() == acc for b in p.bank_ids):
                    cnt['iban_ya_existente'] += 1
                    continue
                b = Bank.create({'partner_id': p.id, 'acc_number': acc, 'company_id': False})
                chg()
                cnt['bancos_creados'] += 1
                xid_set(f'{CIA}_banco_{x["codigo"]}', b)
            # ---- avisos (informativos, no bloquean) y nota en el contacto
            lineas = []
            for x in group:
                if x.get('av', {}).get('resuelto'):
                    cnt['avisos_resueltos_jorge'] += 1
                    continue
                tp = sorted(dudas.get(x['codigo'], set()))
                if x['codigo'] in iban_malos:
                    tp.append('IBAN inválido')
                for t in tp:
                    det = {'Sin NIF': 'La cuenta no tiene NIF en Sage',
                           'NIF placeholder': 'NIF de relleno en Sage (%s); no se carga como NIF' % x.get('nif_raw_orig', ''),
                           'IBAN inválido': 'IBAN no válido en Sage (%s); no se carga el IBAN' % iban_malos.get(x['codigo'], ''),
                           }.get(t, QUE.get(t, ''))
                    avisos.append([ORIGIN, t, x['codigo'], x['rol'], x['nombre'], x['nif_raw'], det, 'Importado'])
                    lineas.append(f"{x['rol']} {x['codigo']}: {t}" + (f" ({det})" if det else ''))
            if lineas:
                marca = f'[Sage {ORIGIN}] Avisos de datos de origen'
                cuerpo = marca + ' (informativo, a corregir en Sage): ' + ' | '.join(lineas)
                ya = env['mail.message'].sudo().search_count([('model', '=', 'res.partner'), ('res_id', '=', p.id),
                                                              ('body', 'ilike', cuerpo[:200].replace('&', '&amp;'))])
                if not ya:
                    p.with_context(mail_notrack=True).message_post(body=cuerpo, message_type='comment',
                                                                   subtype_xmlid='mail.mt_note')
                    chg()
                    cnt['notas_avisos'] += 1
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
nuevos = {k for k in dups_despues if (k not in dups_antes or dups_despues[k] > dups_antes[k]) and k[0] not in sep_vats}
cnt['dup_nif_separados_jorge'] = len({k for k in dups_despues if k[0] in sep_vats})
cnt['dup_nif_activos_despues'] = len(dups_despues)
cnt['dup_nif_activos_introducidos'] = len(nuevos)
for k in sorted(nuevos):
    log('error', '', '', 'dup_nif_introducido', nota=f'{k[0][:3]}… x{dups_despues[k]}')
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
wbx = Workbook()
ws0 = wbx.active
ws0.title = 'Resumen'
rows_by_sheet = {}
for sname, types in SHEETS.items():
    rr = []
    for r in dudas_rows:
        if r[0] in types and r[2] == ORIGIN and str(r[3]).strip() in rol_by_code:
            c = str(r[3]).strip()
            rr.append([r[0], c, rol_by_code.get(c, r[4]), name_by_code.get(c, r[5]), nif_by_code.get(c, r[1]),
                       'No migrado (pendiente de su respuesta)' if c not in mig_codes else 'Migrado',
                       QUE.get(r[0], '')])
    rows_by_sheet[sname] = rr
inv = [d for d in detail if d[3] == 'iban_invalido']
rows_by_sheet['IBAN inválidos'] = [['IBAN inválido', d[2], d[1], name_by_code.get(d[2], ''), nif_by_code.get(d[2], ''),
                                    'Contacto migrado sin ese IBAN', 'IBAN no válido: facilitar el correcto'] for d in inv]
HEAD = ['Tipo de duda', 'Código Sage', 'Rol', 'Nombre', 'NIF', 'Estado en la prueba de importación', 'Qué hay que decidir']
resumen = [['Dudas de proveedores y acreedores para Jorge (%s, Sage 19/11/2026)' % ORIGIN, ''],
           ['Proveedores y acreedores (400/410) en el plan, sin "NO USAR"', cnt['terceros_plan'] - cnt['excluidos_no_usar']],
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
wbx.save(os.path.join(OUT, 'dudas_jorge.xlsx'))

with open(os.path.join(OUT, 'avisos.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    csv.writer(fh, delimiter=';').writerows([['origen', 'tipo_aviso', 'codigo_sage', 'rol', 'nombre', 'nif', 'detalle',
                                              'estado_en_odoo']] + sorted(avisos, key=lambda a: (a[1], a[2])))
cnt['avisos'] = len(avisos)
cnt['importadas_cuentas'] = sum(len(g) for g in groups.values())
with open(os.path.join(OUT, 'propuesta_emparejar_por_nombre.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    csv.writer(fh, delimiter=';').writerows([['codigo_sage', 'rol', 'nombre_sage', 'partner_id', 'nombre_odoo', 'activo',
                                              'es_cliente', 'criterio']] + prop_nombre)
with open(os.path.join(OUT, 'terceros_sin_nif.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    w = csv.writer(fh, delimiter=';')
    w.writerow(['tipo', 'cuenta Sage', 'nombre', 'población', 'provincia', 'email'])
    w.writerows([[x['rol'], x['codigo'], x['nombre'], x['pob'], x['prov'], x['email']]
                 for x in sorted(sin_nif, key=lambda y: (y['rol'], y['codigo']))])

# ------------------------------------------------------------------ mapeo de avisos: cambios previstos/aplicados y fallos de NIF
if av_rows:
    modo = 'aplicado' if APPLY else 'simulado (cambios previstos)'
    with open(os.path.join(OUT, 'avisos_cambios.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.writer(fh, delimiter=';')
        w.writerow(['modo', 'origen', 'codigo_sage', 'rol', 'nombre', 'tipos_aviso', 'acciones_jorge', 'accion', 'nif_sage',
                    'nif_a_cargar', 'iban', 'separada', 'resultado', 'partner_id', 'nota'])
        for x in sorted((y for y in recs if y.get('av')), key=lambda y: (y['rol'], y['codigo'])):
            av = x['av']
            if av['accion'] == 'eliminar':
                res, iban = 'omitido (no se importa)', ''
            else:
                res = x.get('res') or 'no migrado (' + ('NO USAR/excluido B2' if x['nousar'] or x['codigo'] in excluir else 'bloqueado') + ')'
                iban = 'omitido' if av['accion'] == 'dejar_sin_cif' else ('se carga si es válido' if x['iban'] else '')
            w.writerow([modo, ORIGIN, x['codigo'], x['rol'], x['nombre'], ' | '.join(av['tipos']), ' | '.join(av['jorge']),
                        av['accion'], x.get('nif_sage', ''), '' if av['accion'] == 'eliminar' else x['nif'], iban,
                        'sí' if av['separar'] else '', res, x.get('partner', ''), '; '.join(dict.fromkeys(av['notas']))])
        for k, rows in av_sin_cuenta:
            w.writerow([modo, ORIGIN, k[0], k[1], '', ' | '.join(sorted({r['tipo_aviso'] for r in rows})),
                        ' | '.join(sorted({r['accion_jorge'] for r in rows})), rows[0]['accion'], '', '', '', '',
                        'sin cuenta en el origen', '', 'el mapeo trae una cuenta que no está en el plan de este origen'])
    with open(os.path.join(OUT, 'avisos_fallos_nif.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.writer(fh, delimiter=';')
        w.writerow(['origen', 'codigo_sage', 'rol', 'nombre', 'accion', 'nif_cargado', 'pais', 'motivo_validacion_odoo'])
        w.writerows(vat_fallos)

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
