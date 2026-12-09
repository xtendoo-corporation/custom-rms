#!/usr/bin/env python3
"""Ensayo general Sage -> Odoo 19: fotos de la BD, detección de cambios y resumen único de cuadres (OK/KO por bloque).

Se ejecuta en el host con `python3 -I` y habla con PostgreSQL por `docker exec $DB_CT psql` (solo lectura).
  source-snapshot SRC_DB OUT.tsv      contactos de la BD origen: id, active, name, vat (para «no se toca nada»)
  snapshot DB OUT.json                recuentos de las tablas que toca la migración
  changes DB T_START OUT.tsv          filas creadas/modificadas desde T_START (UTC) por tabla
  summary DB SRC_DB OUT RUNS          lee los logs de OUT/run1..runN y escribe el resumen; código 0 solo si todo OK

Sin dependencias externas. No imprime NIF, IBAN ni otros datos del cliente (solo recuentos).
"""
import csv, glob, json, os, re, subprocess, sys

DB_CT = os.environ.get('DB_CT', 'odoo_19-db-1')
TABLES = ['res_company', 'res_partner', 'res_partner_bank', 'account_account', 'account_journal', 'account_payment_term',
          'account_payment_term_line', 'account_move', 'account_move_line', 'account_tax', 'account_fiscal_position',
          'account_asset', 'account_asset_profile', 'account_asset_line', 'account_payment_mode', 'ir_sequence', 'account_analytic_account',
          'account_analytic_applicability', 'project_project', 'project_task']


def q(sql, db):
    r = subprocess.run(['docker', 'exec', DB_CT, 'psql', '-U', 'odoo', '-d', db, '-At', '-F', '\t', '-c', sql],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit('psql: ' + r.stderr.strip()[:300])
    return [l.split('\t') for l in r.stdout.split('\n') if l != '']


def tables(db):
    have = {r[0] for r in q("select table_name from information_schema.tables where table_schema='public'", db)}
    return [t for t in TABLES if t in have]


def cols(db, t):
    return {r[0] for r in q("select column_name from information_schema.columns where table_name='%s'" % t, db)}


def source_snapshot(db, out):
    rows = q("select id, active, coalesce(name,''), coalesce(regexp_replace(upper(vat),'[^A-Z0-9]','','g'),''), customer_rank "
             "from res_partner order by id", db)
    with open(out, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write('\t'.join(r) + '\n')
    print('source_partners=%d' % len(rows))


def snapshot(db, out):
    snap = {t: int(q('select count(*) from %s' % t, db)[0][0]) for t in tables(db)}
    snap['xmlids_sage_mig'] = int(q("select count(*) from ir_model_data where module='sage_mig'", db)[0][0])
    json.dump(snap, open(out, 'w'), indent=1, sort_keys=True)


def changes(db, t0, out):
    res = []
    for t in tables(db):
        c = cols(db, t)
        w = int(q("select count(*) from %s where write_date > '%s'" % (t, t0), db)[0][0]) if 'write_date' in c else 0
        cr = int(q("select count(*) from %s where create_date > '%s'" % (t, t0), db)[0][0]) if 'create_date' in c else 0
        res.append((t, cr, w))
    xm = int(q("select count(*) from ir_model_data where module='sage_mig' and create_date > '%s'" % t0, db)[0][0])
    res.append(('ir_model_data(sage_mig)', xm, 0))
    with open(out, 'w', encoding='utf-8') as f:
        f.write('tabla\tcreadas\tmodificadas\n')
        for r in res:
            f.write('%s\t%d\t%d\n' % r)
    print('cambios creadas=%d modificadas=%d' % (sum(r[1] for r in res), sum(r[2] for r in res)))


# ------------------------------------------------------------------ resumen
def rd(path):
    try:
        return open(path, encoding='utf-8', errors='replace').read()
    except OSError:
        return ''


def csvrows_bom(path):
    try:
        return list(csv.DictReader(open(path, encoding='utf-8-sig', newline=''), delimiter=';'))
    except OSError:
        return []


def csvrows(path):
    try:
        return list(csv.DictReader(open(path, encoding='utf-8', newline='')))
    except OSError:
        return []


class Rep:
    def __init__(self):
        self.lines, self.ko = [], 0

    def add(self, bloque, ok, detalle):
        self.lines.append('%-4s %-34s %s' % ('OK' if ok else 'KO', bloque, detalle))
        self.ko += 0 if ok else 1


def steps(run):
    d = {}
    for l in rd(os.path.join(run, 'steps.tsv')).splitlines():
        p = l.split('\t')
        if len(p) >= 3:
            d[p[0]] = (p[1], p[2])
    return d


def log(run, name):
    fs = sorted(glob.glob(os.path.join(run, '[0-9][0-9]_%s.log' % name)))
    return rd(fs[0]) if fs else ''


def summary(db, src, out, runs):
    rep = Rep()
    r1 = os.path.join(out, 'run1')
    st1 = steps(r1)
    last = os.path.join(out, 'run%d' % runs)
    order = ['companies', 'accounts_meyer', 'accounts_echeck', 'accounts_esama', 'accounts_ata', 'accounts_pyme',
             'accounts_rmsetrjb', 'payment_terms', 'journals', 'banks', 'partners', 'customers', 'assets_convert',
             'assets', 'cartera_convert', 'opening', 'loan', 'compare', 'd_analytic', 'd_calendar', 'd_sepa', 'd_sii']
    for i in range(1, runs + 1):
        st = steps(os.path.join(out, 'run%d' % i))
        bad = [n for n in order if n in st and st[n][0] != 'OK']
        rep.add('pasos pasada %d' % i, bool(st) and not bad, '%d pasos, KO: %s' % (len(st), ', '.join(bad) or 'ninguno'))

    # 1 compañías
    cos = {r[0]: r[1] for r in q("select name, res_id from ir_model_data where module='sage_mig' and model='res.company' "
                                 "and name like 'company\\_%'", db)}
    n = int(q('select count(*) from res_company', db)[0][0])
    rep.add('1 compañías', n == 8 and len(cos) == 5, '%d compañías (3 operativas + %d solo contabilidad)' % (n, len(cos)))

    # 2 planes de cuentas: cada cuenta del informe de la 1.ª pasada existe en Odoo con ese código
    keys = {'meyer': None, 'echeck': None, 'esama': None, 'ata': None, 'pyme': None, 'rmsetrjb': None}
    tot_miss, tot_exp, det = 0, 0, []
    for key in keys:
        rows = csvrows(os.path.join(r1, 'accounts_%s.csv' % key))
        for cia in sorted({r['cia'] for r in rows}):
            cid = {'rms': 1, 'et': 2, 'rjb': 3}.get(cia)
            if cid is None:
                cid = int(cos.get('company_' + cia, 0) or 0)
            want = {(r['codigo_odoo'].split('>')[-1] if r['accion'] == 'RECODE' else r['codigo_sage']) for r in rows
                    if r['cia'] == cia and r['accion'] not in ('AGREGADA_BASE', 'SKIP') and r['codigo_sage']}
            have = {r[0] for r in q("select code_store->>'%d' from account_account where code_store ? '%d'" % (cid, cid), db)} \
                if cid else set()
            miss = want - have
            tot_miss += len(miss); tot_exp += len(want)
            det.append('%s %d/%d' % (cia, len(want) - len(miss), len(want)))
    rep.add('2 planes de cuentas (8 soc.)', tot_exp > 0 and tot_miss == 0, '%s; faltan %d' % (', '.join(det), tot_miss))

    # 3 formas de pago / 4 diarios / 5 bancos
    n_pt = int(q("select count(*) from ir_model_data where module='sage_mig' and model='account.payment.term'", db)[0][0])
    rep.add('3 formas de pago', n_pt > 0 and st1.get('payment_terms', ('KO',))[0] == 'OK', '%d plazos con xmlid sage_mig' % n_pt)
    jr = {(r[0], r[1]) for r in q("select company_id, code from account_journal where active and company_id in (1,2,3) "
                                 "and code in ('A','D','E','F')", db)}
    miss = [(c, k) for c in '123' for k in 'ADEF' if (c, k) not in jr]
    gr = int(q("select count(*) from account_journal where code='GR' or id in (select res_id from ir_model_data "
               "where module='sage_mig' and model='account.journal' and name like '%\\_journal\\_gr')", db)[0][0])
    inv = int(q("select count(*) from account_journal where type='sale' and code='INV' and active", db)[0][0])
    rep.add('4 diarios A,D,E,F sin GR', not miss and gr == 0 and inv == 0,
            '12 diarios %s; diarios GR: %d; diarios INV activos: %d' % ('presentes' if not miss else 'faltan %s' % miss, gr, inv))
    bj = q("select j.company_id, pb.acc_number, a.code_store->>(j.company_id::text) from account_journal j "
           "join account_account a on a.id=j.default_account_id left join res_partner_bank pb on pb.id=j.bank_account_id "
           "where j.type='bank' and j.id in (select res_id from ir_model_data where module='sage_mig' and model='account.journal' "
           "and name like '%\\_journal\\_%\\_%')", db)
    suf = lambda r: (r[0], (r[1] or '')[-4:])
    f573 = {suf(r): r[2] for r in bj if r[2].startswith('573')}
    bad573 = f573 != {('2', '5855'): '573000001', ('3', '0116'): '573000002', ('1', '2025'): '573000006', ('1', '1924'): '573000007', ('1', '2111'): '573000008'}
    no_rjb_bkt = [r for r in bj if suf(r) in (('3', '5394'), ('3', '0293'))] + \
        q("select id from res_partner_bank where right(regexp_replace(acc_number,'\\s','','g'),4) in ('5394','0293') "
          "and partner_id=(select partner_id from res_company where id=3)", db)
    rep.add('5 bancos propios', st1.get('banks', ('KO',))[0] == 'OK' and len(bj) == 18 and not bad573 and not no_rjb_bkt,
            '%d diarios banco (EUROPE CHECK ignorado); cuentas 573: %s; RJB Bankinter EUR 5394/GBP 0293 sin cargar: %s' % (
                len(bj), ', '.join('%s·%s→%s' % (k[0], k[1], v) for k, v in sorted(f573.items())) or 'ninguna',
                'sí' if not no_rjb_bkt else 'NO (%d)' % len(no_rjb_bkt)))

    # 6 proveedores/acreedores y «no se toca nada»
    pv = int(q("select count(*) from ir_model_data where module='sage_mig' and model='res.partner' and name ~ '_(proveedor|acreedor)_'", db)[0][0])
    src = {}
    for l in rd(os.path.join(out, 'source_partners.tsv')).splitlines():
        p = l.split('\t')
        src[p[0]] = p
    now = {r[0]: r for r in q("select id, active, coalesce(name,''), coalesce(regexp_replace(upper(vat),'[^A-Z0-9]','','g'),'') "
                              "from res_partner", db)}
    gone = [i for i in src if i not in now]
    react = [i for i in src if i in now and src[i][1] == 'f' and now[i][1] == 't']
    deact = [i for i in src if i in now and src[i][1] == 't' and now[i][1] == 'f']
    renamed = [i for i in src if i in now and src[i][2] != now[i][2]]
    # los contactos de las propias compañías cambian de NIF a propósito (datos_sociedades.csv, local): se excluyen
    own = {str(r[0]) for r in q("select partner_id from res_company", db)}
    vatchg = [i for i in src if i in now and i not in own and src[i][3] and src[i][3] != now[i][3] and 'ES' + src[i][3] != now[i][3]]   # el prefijo ES del NIF de la compañía se propaga a sus contactos hijos (company_data): no es cambio real
    # duplicados dentro de la misma compañía (las sociedades tienen contactos propios); se excluyen los grupos en los que todos los
    # contactos son cuentas Sage mantenidas separadas a propósito (decisión de Jorge: mismo NIF, nombre distinto)
    hay_av = os.path.isfile(os.path.join(out, 'run1', 'partners', 'rmsetrjb', 'avisos_cambios.csv'))
    xm = "(select res_id from ir_model_data where module='sage_mig' and model='res.partner' and (name ~ '_proveedor_' or name ~ '_acreedor_'))"
    dup = q("select count(*) from (select regexp_replace(upper(vat),'[^A-Z0-9]','','g') v, coalesce(company_id,0) c, count(*) n, "
            "count(*) filter (where id in " + xm + ") k from res_partner where active and parent_id is null "
            "and vat is not null and vat<>'' group by 1,2 having count(*)>1) x where n<>k or " + ('false' if hay_av else 'true'), db)[0][0]
    rep.add('6 proveedores y acreedores', pv > 0 and st1.get('partners', ('KO',))[0] == 'OK', '%d contactos con xmlid proveedor/acreedor' % pv)
    rep.add('6b contactos previos intactos', not gone and not react and not deact and not renamed and not vatchg,
            '%d previos; desaparecidos %d, reactivados %d, archivados nuevos %d, nombre cambiado %d, NIF cambiado %d (clientes ya importados no se tocan)'
            % (len(src), len(gone), len(react), len(deact), len(renamed), len(vatchg)))
    srcdup = int(src_dups(src, out))
    rep.add('6c NIF duplicados activos', int(dup) <= srcdup, '%s ahora, %d ya en el origen (preexistentes)' % (dup, srcdup))
    # 6d avisos de Jorge: cada cuenta mapeada tiene resultado (omitida / creada / emparejada); ninguna sin cuenta ni con error
    av = []
    for d in sorted(glob.glob(os.path.join(r1, 'partners', '*', 'avisos_cambios.csv'))):
        av += csvrows_bom(d)
    if av:
        cnt = {}
        for r in av:
            k = r['resultado'].split(' ')[0]
            cnt[k] = cnt.get(k, 0) + 1
        bad = [r for r in av if r['resultado'].split(' ')[0] not in ('omitido', 'creado', 'emparejado')]
        rep.add('6d avisos de Jorge (mapeo)', not bad, '%d cuentas mapeadas: %s; sin resultado/no migradas: %d'
                % (len(av), ', '.join('%s %d' % kv for kv in sorted(cnt.items())), len(bad)))
    cu = int(q("select count(*) from ir_model_data where module='sage_mig' and name='rmsetrjb_cliente_430003213'", db)[0][0])
    rep.add('7 clientes de cartera', cu == 1 and st1.get('customers', ('KO',))[0] == 'OK', 'cliente 430003213 con xmlid: %d' % cu)

    # 8 activos
    a = log(r1, 'assets')
    ctrl = re.findall(r'^CTRL_(?:ACC|SALDO) .* (OK|DIF|KO\w*)\s*$', a, re.M)
    m = re.search(r'RESULT filas=(\d+) migradas=(\d+) descartadas=(\d+)', a)
    rep.add('8 activos (4 sociedades)', 'CONTROL OK' in a and ctrl and all(c == 'OK' for c in ctrl),
            '%s; %d controles cuenta/saldo OK de %d' % (m.group(0) if m else 'sin RESULT', sum(c == 'OK' for c in ctrl), len(ctrl)))

    # 8b terrenos de Europe Check: ficha sin cuadro de amortización; la suma de la 21x cuadra con el inventario
    ec = q("select a.id, a.purchase_value, a.state, d.name, (select count(*) from account_asset_line l where l.asset_id=a.id and l.type='depreciate') "
           "from account_asset a join ir_model_data d on d.model='account.asset' and d.res_id=a.id and d.module='sage_mig' "
           "and d.name like 'europe\\_check\\_asset\\_%'", db)
    terr = [r for r in ec if r[3].startswith('europe_check_asset_21000000-')]
    tot21 = round(sum(float(r[1]) for r in ec), 2)
    tterr = round(sum(float(r[1]) for r in terr), 2)
    sal = sum(float(r['saldo']) for r in csvrows(os.path.join(r1, 'assets', 'saldos.csv'))
              if r['cia'] == 'europe_check' and r['cuenta'].startswith('21'))
    rep.add('8b terrenos EUROPE CHECK', len(ec) == 20 and len(terr) == 3 and all(r[4] == '0' and r[2] == 'open' for r in terr)
            and abs(tterr - 308125.43) < 0.005 and abs(tot21 - 537585.59) < 0.005 and abs(tot21 - round(sal, 2)) < 0.005,
            '%d fichas (17 + %d terrenos); terrenos %.2f sin cuadro de amortización (%s líneas); suma fichas 21x %.2f = inventario %.2f' % (
                len(ec), len(terr), tterr, ','.join(r[4] for r in terr), tot21, sal))

    # 9 cartera, pool, hipoteca, apertura
    pool = csvrows(os.path.join(r1, 'cartera', 'cuadre_pool.csv'))
    if pool:
        bad = [p for p in pool if abs(float(p['diferencia'] or 0)) > 0.005]
        rep.add('9a pool bancario', not bad, '%d controles, diferencias: %d' % (len(pool), len(bad)))
    op = log(r1, 'opening')
    cont = re.findall(r'^RESULT cia=(\w+).* controles_ok=(\d+)', op, re.M)
    rep.add('9b apertura (controles B7)', st1.get('opening', ('KO',))[0] == 'OK' and bool(cont) and all(int(c[1]) >= 9 for c in cont),
            ', '.join('%s %s/9' % c for c in cont) or 'sin RESULT')
    lo = log(r1, 'loan')
    if lo:
        rep.add('9c hipoteca ET', 'CTRL' in lo and ' OK' in lo and 'COMMITTED' in lo, (re.search(r'^RESULT .*$', lo, re.M) or [''])[0] if re.search(r'^RESULT .*$', lo, re.M) else 'sin RESULT')
    co = log(r1, 'compare')
    secs = re.findall(r'^SECTION (.*)$', co, re.M)
    m = re.search(r'^RESULT diferencia_total=(\S+)', co, re.M)
    rep.add('9d comparador Sage vs Odoo', bool(m) and float(m.group(1)) == 0 and 'OK' in co, '%d secciones, diferencia total %s' % (len(secs), m.group(1) if m else '?'))

    # 11 D: analítica Sage, aplicabilidad, calendario, SEPA, SII
    def djson(run, name):
        try:
            return json.loads(rd(os.path.join(run, 'd', name + '.json')).strip().splitlines()[-1])
        except Exception:
            return {}
    aa = q("select code, name->>'en_US', plan_id, company_id, active from account_analytic_account where code ~ '^[0-9]+$' "
           "and id in (select res_id from ir_model_data where module='sage_mig' and model='account.analytic.account') order by code::int", db)
    plan = q("select id from account_analytic_plan where name->>'en_US'='Project'", db)
    ok_aa = len(aa) == 15 and [a[0] for a in aa] == [str(i) for i in range(1, 16)] and all(a[3] == '' and a[4] == 't' and a[2] == plan[0][0] for a in aa)
    rep.add('11a analíticas Sage (15)', ok_aa, '%d con code 1..15, sin compañía, plan Project; creadas en pasada 1: %d' % (
        len(aa), len(djson(r1, 'analytic').get('sage_analiticas', {}).get('creadas', []))))
    ef = (djson(r1, 'analytic').get('aplicabilidad_efectiva') or {})
    want = {'bill/6xx': 'optional', 'bill/7xx': 'optional', 'general/6xx': 'optional', 'general/7xx': 'optional',
            'purchase_order/6xx': 'optional', 'invoice/6xx': 'unavailable', 'invoice/7xx': 'unavailable', 'sale_order/6xx': 'unavailable'}
    bad = {k: ef.get(k) for k, v in want.items() if ef.get(k) != v}
    rep.add('11b aplicabilidad analítica', bool(ef) and not bad, 'compras/asientos 6-7 optativa, ventas no disponible%s' % ((' KO %s' % bad) if bad else ''))
    cal = djson(r1, 'calendar')
    ntask = int(q("select count(*) from ir_model_data where module='sage_mig' and model='project.task' and name like 'task\\_calfiscal\\_%'", db)[0][0])
    npub = int(q("select count(*) from project_project p join ir_model_data d on d.model='project.project' and d.res_id=p.id "
                 "and d.module='sage_mig' and d.name like 'proj\\_calfiscal\\_%' where p.privacy_visibility<>'followers'", db)[0][0])
    rep.add('11c calendario fiscal', ntask > 0 and not cal.get('sin_interpretar', ['x']) and npub == 0,
            '%d tareas con xmlid, 0 sin interpretar; proyectos no privados (solo seguidores): %d' % (ntask, npub))
    sepa = djson(r1, 'sepa')
    if 'd_sepa' in st1:
        rep.add('11d SEPA (solo con datos)', bool(sepa.get('modulos')) and all(v == 'installed' for v in sepa['modulos'].values()),
                'módulos instalados; pendientes (sin datos, no se inventan): sufijo acreedor %d sociedades, subcuentas 572/573 %d' % (
                    len(sepa.get('acreedor', {}).get('pendiente', [])), len(sepa.get('cuentas_572', {}).get('pendientes', []))))
    else:
        nid = q("select count(*) from res_company where coalesce(sepa_creditor_identifier,'')<>''", db)[0][0]
        nman = q("select count(*) from account_banking_mandate", db)[0][0]
        rep.add('11d SEPA desactivado (Jorge: sin recibos domiciliados)', nid == '0' and nman == '0',
                'paso d_sepa no ejecutado (D_SEPA=1 lo activa); sufijo/identificador de acreedor cargados: %s, mandatos: %s' % (nid, nman))
    sii = q("select id, sii_enabled from res_company order by id", db)
    certs = q("select count(*) from l10n_es_aeat_certificate", db) if 'l10n_es_aeat_certificate' in {r[0] for r in q("select table_name from information_schema.tables where table_schema='public'", db)} else [['0']]
    cr = int(q("select count(*) from ir_cron where active and (cron_name ilike '%sii%' or cron_name ilike '%aeat%')", db)[0][0])
    edi = q("select state from ir_module_module where name in ('l10n_es_edi_sii','l10n_es_aeat_sii_oca') order by name", db)
    rep.add('11e SII OCA (sin certificado)', [r[1] for r in sii if r[0] in ('1', '2')] == ['t', 't'] and all(r[1] != 't' for r in sii if r[0] not in ('1', '2'))
            and int(certs[0][0]) == 0 and cr == 0 and edi and [e[0] for e in edi] == ['installed', 'uninstalled'],
            'SII solo en RMS y ET; certificados %s; crons SII/AEAT activos %d; core EDI desinstalado, OCA instalado' % (certs[0][0], cr))

    # 10 idempotencia (2.ª pasada y siguientes)
    for i in range(2, runs + 1):
        d = os.path.join(out, 'run%d' % i)
        rows = [l.split('\t') for l in rd(os.path.join(d, 'cambios.tsv')).splitlines()[1:]]
        nc = sum(int(r[1]) for r in rows); nm = sum(int(r[2]) for r in rows)
        s0 = json.load(open(os.path.join(d, 'snapshot_before.json'))) if os.path.exists(os.path.join(d, 'snapshot_before.json')) else {}
        s1 = json.load(open(os.path.join(d, 'snapshot_after.json'))) if os.path.exists(os.path.join(d, 'snapshot_after.json')) else {}
        diff = {k: s1.get(k, 0) - s0.get(k, 0) for k in s1 if s1.get(k, 0) != s0.get(k, 0)}
        det = '; '.join('%s: +%d/~%d' % (r[0], int(r[1]), int(r[2])) for r in rows if int(r[1]) or int(r[2]))
        rep.add('10 pasada %d = 0 cambios' % i, nc == 0 and nm == 0 and not diff and s0 != {},
                'filas creadas %d, modificadas %d%s%s' % (nc, nm, (' [' + det + ']') if det else '', (' recuentos %s' % diff) if diff else ''))
    print('ENSAYO GENERAL %s  (BD %s)' % ('OK' if not rep.ko else 'KO (%d bloques)' % rep.ko, db))
    print('\n'.join(rep.lines))
    return 0 if not rep.ko else 1


def src_dups(src, out):
    """NIF activos duplicados en la BD origen (se calcula de la foto, sin tocar la BD)."""
    from collections import Counter
    c = Counter(p[3] for p in src.values() if p[1] == 't' and p[3])
    return sum(1 for v in c.values() if v > 1)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'source-snapshot':
        source_snapshot(sys.argv[2], sys.argv[3])
    elif cmd == 'snapshot':
        snapshot(sys.argv[2], sys.argv[3])
    elif cmd == 'changes':
        changes(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'summary':
        sys.exit(summary(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])))
    else:
        raise SystemExit('uso: %s' % __doc__)
