# B6 · Bancos propios Sage -> Odoo 19. Ejecutar con `odoo shell -d BD < banks.py`.
# Sin APPLY=1 simula (rollback). Idempotente: xmlid sage_mig.<cia>_journal_<ent><iban4>_<divisa>,
# sage_mig.<cia>_partnerbank_<ent><iban4>_<divisa>, sage_mig.bank_<BIC>. Nunca borra; solo crea/actualiza/archiva.
# Entorno: BANKS_CSV (CSV de bancos propios), BANKS_PARAMS (opcional: cia,iban4,divisa,subcuenta), APPLY.
# Datos del cliente fuera de git. Salida: informe en JSON con IBAN enmascarados.
import os, re, csv, json, unicodedata

APPLY = os.environ.get('APPLY') == '1'
CSV_IN = os.environ.get('BANKS_CSV', '/tmp/b6/bancos.csv')
PARAMS = os.environ.get('BANKS_PARAMS', '/tmp/b6/subcuentas.csv')
MOD = 'sage_mig'
CIA_CODES = {'rmsproaudio': 'rms', 'espaciotecnologicoaudiovisual': 'et', 'rjbproaudio': 'rjb'}
ENT3 = {'CAIXABANK': 'CAI', 'SANTANDER': 'SAN', 'DEUTSCHE BANK': 'DEU', 'KUTXABANK': 'KUT',
        'BBVA': 'BBV', 'UNICAJA': 'UNI', 'BANKINTER': 'BKT'}
PLACEHOLDER_ACCOUNT = '572000'   # genérica de l10n_es mientras Jorge no da la subcuenta de cada IBAN (moneda extranjera: 573, ver mapeo/bancos_subcuentas.csv)

def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'[^a-z0-9]', '', s)
    return re.sub(r'(sl|sa)$', '', s)

def mask(iban):
    i = re.sub(r'\s', '', iban or '')
    return i[:4] + '…' + i[-4:] if len(i) > 8 else '***'

def iban_ok(iban):
    if not re.fullmatch(r'[A-Z]{2}\d{2}[A-Z0-9]{11,30}', iban):
        return False
    r = iban[4:] + iban[:4]
    return int(''.join(str(int(c, 36)) for c in r)) % 97 == 1

IMD = env['ir.model.data']
def xid_get(name, model):
    rid = IMD._xmlid_to_res_id('%s.%s' % (MOD, name), raise_if_not_found=False)
    return env[model].browse(rid).exists() if rid else env[model]
def xid_set(name, rec):
    if not IMD.search_count([('module', '=', MOD), ('name', '=', name)]):
        IMD.create({'module': MOD, 'name': name, 'model': rec._name, 'res_id': rec.id, 'noupdate': True})

rep = {'apply': APPLY, 'created': [], 'updated': [], 'unchanged': [], 'archived': [], 'ignored': [],
       'conflicts': [], 'credit_lines': [], 'pending_subaccount': []}

# --- lectura del CSV
rows, credit, section = [], [], 'banks'
for r in csv.reader(open(CSV_IN, encoding='utf-8')):
    r = [c.strip() for c in r] + [''] * 6
    if r[0].upper().startswith('LINEAS DE CREDITO'):
        section = 'credit'; continue
    if r[0].upper() in ('SOCIEDAD', 'CUENTAS BANCARIAS') or not r[0]:
        continue
    (rows if section == 'banks' else credit).append(r)

params, skip = {}, set()
if os.path.exists(PARAMS):
    # cia,iban4,divisa,subcuenta[,accion]: accion=no_cargar -> ni diario ni cuenta bancaria (p. ej. cuentas que no existen en Sage)
    for p in csv.DictReader(open(PARAMS, encoding='utf-8')):
        k = (p['cia'].strip(), p['iban4'].strip(), p['divisa'].strip().upper())
        if (p.get('accion') or '').strip() == 'no_cargar':
            skip.add(k)
        elif (p.get('subcuenta') or '').strip():
            params[k] = p['subcuenta'].strip()

companies = {}
for c in env['res.company'].search([]):
    k = CIA_CODES.get(norm(c.name))
    if k: companies[k] = c
cia_of = lambda name: CIA_CODES.get(norm(name))

Journal, PBank, Bank, Cur, Account = (env['account.journal'], env['res.partner.bank'], env['res.bank'],
                                      env['res.currency'], env['account.account'])
used_codes = {}
n_by_ent = {}

for soc, ent, iban, bic, ccy in [r[:5] for r in rows]:
    iban = re.sub(r'\s', '', iban).upper(); ccy = ccy.upper(); item = '%s %s %s %s' % (soc, ent, ccy, mask(iban))
    cia = cia_of(soc)
    if (cia, iban[-4:], ccy) in skip:
        rep['ignored'].append({'item': item, 'motivo': 'no se carga (decisión de Jorge: no existe en Sage; se creará en Odoo)'}); continue
    if not cia or cia not in companies:
        rep['ignored'].append({'item': item, 'motivo': 'sociedad sin compañía en esta BD'}); continue
    if not iban_ok(iban):
        rep['conflicts'].append({'item': item, 'motivo': 'IBAN inválido (mod 97)'}); continue
    cur = Cur.with_context(active_test=False).search([('name', '=', ccy)], limit=1)
    if not cur:
        rep['conflicts'].append({'item': item, 'motivo': 'divisa %s no existe' % ccy}); continue
    if not cur.active:
        cur.write({'active': True}); rep['updated'].append({'item': 'res.currency %s activada' % ccy, 'campos': ['active']})
    company = companies[cia]; cenv = env['res.company'].browse(company.id)
    ent3 = ENT3.get(ent.upper(), re.sub(r'[^A-Z]', '', ent.upper())[:3] or 'BNK')
    key = '%s%s_%s' % (ent3.lower(), iban[-4:], ccy.lower())
    # banco (res.bank, compartido)
    bank = xid_get('bank_%s' % bic, 'res.bank') if bic else Bank
    if bic and not bank:
        bank = Bank.search([('bic', '=', bic)], limit=1)
        if not bank:
            bank = Bank.create({'name': ent.title(), 'bic': bic}); rep['created'].append({'item': 'res.bank %s' % bic})
        xid_set('bank_%s' % bic, bank)
    # cuenta bancaria de la compañía
    partner = company.partner_id
    pb = xid_get('%s_partnerbank_%s' % (cia, key), 'res.partner.bank')
    if not pb:
        pb = PBank.with_context(active_test=False).search([('partner_id', '=', partner.id)]).filtered(
            lambda b: re.sub(r'\s', '', b.acc_number or '').upper() == iban)[:1]
    pvals = {'partner_id': partner.id, 'acc_number': iban, 'bank_id': bank.id or False, 'currency_id': cur.id}
    if not pb:
        pb = PBank.create(pvals); rep['created'].append({'item': 'res.partner.bank %s %s' % (cia, mask(iban))})
    else:
        ch = {k: v for k, v in pvals.items() if pb._fields[k].convert_to_write(pb[k], pb) != v and k != 'acc_number'}
        if ch: pb.write(ch); rep['updated'].append({'item': 'res.partner.bank %s %s' % (cia, mask(iban)), 'campos': sorted(ch)})
    xid_set('%s_partnerbank_%s' % (cia, key), pb)
    # subcuenta
    code = params.get((cia, iban[-4:], ccy))
    acc = Account
    for cand in ([code] if code else [PLACEHOLDER_ACCOUNT + '000', PLACEHOLDER_ACCOUNT]):   # plan Sage 9 dígitos (572000000) o l10n_es (572000)
        acc = Account.with_company(company).search([('code', '=', cand), ('company_ids', 'in', company.id)], limit=1)
        if acc:
            break
    if not acc and code:
        # subcuenta indicada por Jorge que aún no está en el plan (p. ej. 573000008 Kutxabank USD: la crea él en Sage): se crea vacía, sin saldo
        acc = Account.with_company(company).create({'code': code, 'name': '%s %s ****%s' % (ent.title(), ccy, iban[-4:]),
                                                    'account_type': 'asset_cash', 'company_ids': [(6, 0, [company.id])]})
        rep['created'].append({'item': 'cuenta %s %s (no estaba en el plan)' % (cia, code)})
    if not acc:
        rep['conflicts'].append({'item': item, 'motivo': 'cuenta %s no existe' % (code or PLACEHOLDER_ACCOUNT)}); continue
    if not code: rep['pending_subaccount'].append(item)
    # diario
    j = xid_get('%s_journal_%s' % (cia, key), 'account.journal')
    jvals = {'name': '%s %s ·%s' % (ent.title(), ccy, iban[-4:]), 'type': 'bank', 'company_id': company.id,
             'currency_id': cur.id if ccy != 'EUR' else False, 'bank_account_id': pb.id}
    if not j:
        pref = ent3.upper()
        code_j = next('%s%d' % (pref, n) for n in range(1, 10)
                      if not Journal.with_context(active_test=False).search_count([('company_id', '=', company.id), ('code', '=', '%s%d' % (pref, n))]))
        j = Journal.with_company(company).create(dict(jvals, code=code_j, default_account_id=acc.id))
        xid_set('%s_journal_%s' % (cia, key), j); rep['created'].append({'item': 'diario %s %s %s' % (cia, j.code, mask(iban))})
    else:
        if not j.active: jvals['active'] = True
        if j.default_account_id != acc and not env['account.move.line'].search_count([('journal_id', '=', j.id)]):
            jvals['default_account_id'] = acc.id
        ch = {k: v for k, v in jvals.items() if j._fields[k].convert_to_write(j[k], j) != v}
        if ch: j.write(ch); rep['updated'].append({'item': 'diario %s %s %s' % (cia, j.code, mask(iban)), 'campos': sorted(ch)})
        else: rep['unchanged'].append({'item': 'diario %s %s %s' % (cia, j.code, mask(iban))})

# --- archivar los BNK1 vacíos (solo sin apuntes ni extractos)
for cia, company in companies.items():
    for j in Journal.with_context(active_test=False).search([('company_id', '=', company.id), ('code', '=', 'BNK1'), ('type', '=', 'bank')]):
        nm = env['account.move'].search_count([('journal_id', '=', j.id)])
        nl = env['account.move.line'].search_count([('journal_id', '=', j.id)])
        ns = env['account.bank.statement'].search_count([('journal_id', '=', j.id)])
        if nm or nl or ns:
            rep['conflicts'].append({'item': 'diario BNK1 %s' % cia, 'motivo': 'tiene apuntes (%d asientos, %d extractos): NO se archiva' % (nm, ns)})
        elif j.active:
            j.write({'active': False}); rep['archived'].append({'item': 'diario BNK1 %s (id %d)' % (cia, j.id)})
        else:
            rep['unchanged'].append({'item': 'diario BNK1 %s ya archivado' % cia})

# --- líneas de crédito: solo informe (no se crean diarios)
for soc, ent, contrato, cuenta, limite, vto in [r[:6] for r in credit]:
    rep['credit_lines'].append({'sociedad': soc, 'entidad': ent, 'contrato': mask(contrato) if re.match(r'ES\d\d', contrato.replace(' ', '')) else contrato[:4] + '…' + contrato[-3:],
                                'cuenta_vinculada': mask(cuenta), 'limite': limite, 'vencimiento': vto,
                                'duda': 'Contrato idéntico en RMS, ET y RJB (misma póliza CaixaBank): ¿a qué sociedad pertenece / se reparte el límite?' if ent.upper() == 'CAIXABANK' else ''})

nchg = len(rep['created']) + len(rep['updated']) + len(rep['archived'])
rep['summary'] = {'filas_banco': len(rows), 'creados': len(rep['created']), 'actualizados': len(rep['updated']),
                  'archivados': len(rep['archived']), 'sin_cambios': len(rep['unchanged']),
                  'ignorados': len(rep['ignored']), 'conflictos': len(rep['conflicts']), 'cambios_totales': nchg,
                  'sin_subcuenta': len(rep['pending_subaccount'])}
print('REPORT ' + json.dumps(rep, ensure_ascii=False))
if APPLY: env.cr.commit(); print('COMMITTED')
else: env.cr.rollback(); print('ROLLBACK')
