# D4 · Bancos propios / SEPA. DESACTIVADO por defecto en run_all.sh (D_SEPA=1): Jorge 24-nov no emite recibos domiciliados. Módulos account_payment_order, account_banking_mandate (+ SEPA CT/DD) ya instalados en la BD.
# El Excel "Bancos propios Lineas de credito" NO trae sufijo ni identificador de acreedor: no se inventan. Si llega un CSV
# opcional D_SEPA_CSV (cia,sufijo) se calcula el identificador ES+DD+sufijo+NIF (ISO 7064) y se carga en la compañía.
# Las subcuentas 572 sin cuenta localizable por IBAN se listan como pendientes (no se crean).
CIA = {'rms proaudio sl': 1, 'espacio tecnologico audiovisual sl': 2, 'rjb proaudio sl': 3, 'europe check audio sl': 5}
ws = sheet('uid235_Bancos propios Lineas de credito.xlsx')
banks = []
for r in ws.iter_rows(min_row=3, values_only=True):
    if not r[0] or str(r[0]).upper().startswith('LINEAS'):
        break
    if r[2]:
        banks.append((norm(r[0]), r[1], re.sub(r'\s', '', r[2]), r[4]))
rep['modulos'] = {m.name: m.state for m in env['ir.module.module'].search([('name', 'in', ['account_payment_order', 'account_banking_mandate', 'account_banking_sepa_credit_transfer', 'account_banking_sepa_direct_debit'])])}
mask = lambda i: i[:4] + '…' + i[-4:]
rep['cuentas_572'] = {'con_subcuenta': [], 'pendientes': [], 'sin_compania': []}
for cname, ent, iban, cur in banks:
    cid = CIA.get(cname)
    if not cid:
        rep['cuentas_572']['sin_compania'].append((cname, ent, mask(iban))); continue
    comp = env['res.company'].browse(cid)
    last4 = iban[-4:]
    accs = env['account.account'].with_company(cid).search([('code', '=like', '57%'), ('company_ids', 'in', cid)]).filtered(lambda a: last4 in re.sub(r'\D', '', a.name or ''))
    item = (comp.name, ent, cur, mask(iban))
    if accs:
        rep['cuentas_572']['con_subcuenta'].append(item + (accs[0].with_company(cid).code,))
    else:
        rep['cuentas_572']['pendientes'].append(item)
rep['cuentas_572']['nota_europe_check'] = 'EUROPE CHECK (id 5): cuenta sin diario ni subcuenta 572 localizada; pendiente.'
# --- identificador de acreedor (solo con sufijo facilitado)
def es_creditor_id(nif, suf):
    base = suf + nif
    s = base + 'ES00'
    n = int(''.join(str(int(c, 36)) for c in s))
    return 'ES%02d%s' % (98 - n % 97, base)
rep['acreedor'] = {'cargado': [], 'pendiente': []}
path = os.environ.get('D_SEPA_CSV')
suf = {}
if path and os.path.exists(path):
    import csv
    for r in csv.DictReader(open(path, encoding='utf-8')):
        suf[int(r['cia'])] = r['sufijo'].strip()
for cid in (1, 2, 3):
    comp = env['res.company'].browse(cid)
    nif = re.sub(r'[^A-Z0-9]', '', (comp.vat or '').upper().replace('ES', '', 1) if (comp.vat or '').upper().startswith('ES') else (comp.vat or '').upper())
    if cid in suf and nif:
        ident = es_creditor_id(nif, suf[cid])
        if comp.sepa_creditor_identifier != ident:
            comp.sepa_creditor_identifier = ident
        rep['acreedor']['cargado'].append((comp.name, 'sufijo ' + suf[cid]))
    else:
        rep['acreedor']['pendiente'].append((comp.name, 'falta sufijo/identificador SEPA (no viene en el Excel ni en los correos recibidos)'))
finish()
