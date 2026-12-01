"""Arreglos de datos de hallazgos RMS (compañía 1, RMS PROAUDIO). IDEMPOTENTE.

Uso (odoo shell, SOLO con OK de Dani; por defecto es simulación y hace ROLLBACK):
    APPLY=1 odoo shell -d <bd> < aplicar_arreglos.py          # aplica
    odoo shell -d <bd> < aplicar_arreglos.py                  # simulación
    CREAR_DIARIOS=1 ...                                        # además crea Caja y VISA (decisión de Jorge)

Secciones:
  1. Hotel: impuesto por defecto 10 % S en la cuenta 629000003 (Gastos Viaje HOTEL).
  2. UPS: posición fiscal «No sujeto por reglas de localización» en los proveedores UPS.
  3. DUA/SII: diario de compras «IVA importación (DUA)» SIN SII para la factura de Altius que solo lleva IVA importación.
  4. (CREAR_DIARIOS=1) Diarios Caja y VISA sobre cuentas existentes.
"""
import os

APPLY = bool(os.environ.get('APPLY'))
CREAR_DIARIOS = bool(os.environ.get('CREAR_DIARIOS'))
COMPANY_ID = 1
HOTEL_ACCOUNT = '629000003'
UPS_NAMES = ('UPS SCS SPAIN', 'UNITED PARCEL SERVICE')
FP_NO_SUJETO_NAME = 'Régimen No sujeto por reglas de localización'
DUA_JOURNAL_CODE = 'DUAIM'
CAJA = {'code': 'CAJA', 'name': 'Caja', 'account': '570000000'}
VISA = {'code': 'VISA', 'name': 'VISA', 'account': '572000000'}

def es(model):
    return env[model].with_context(lang='es_ES')

company = es('res.company').browse(COMPANY_ID)
assert company.exists() and 'RMS' in company.name, company.name
out = []


def log(msg):
    out.append(msg)
    print(msg)


# 1. Hotel -------------------------------------------------------------
tax10 = es('account.tax').search([('company_id', '=', COMPANY_ID), ('type_tax_use', '=', 'purchase'),
                                  ('name', '=', '10% S')], limit=1)
acc = es('account.account').with_company(company).search([('code', '=', HOTEL_ACCOUNT)], limit=1)
if not (tax10 and acc):
    log('1. HOTEL: OMITIDO (falta impuesto «10%% S» o cuenta %s)' % HOTEL_ACCOUNT)
elif acc.tax_ids == tax10:
    log('1. HOTEL: ya está (%s -> %s)' % (acc.code, tax10.name))
else:
    acc.tax_ids = [(6, 0, tax10.ids)]
    log('1. HOTEL: %s «%s» -> impuesto por defecto %s' % (acc.code, acc.name, tax10.name))

# 2. UPS ---------------------------------------------------------------
fp = es('account.fiscal.position').search([('company_id', '=', COMPANY_ID), ('name', '=', FP_NO_SUJETO_NAME)], limit=1)
domain = ['|'] * (len(UPS_NAMES) - 1) + [('name', 'ilike', n) for n in UPS_NAMES]
ups = es('res.partner').search(domain + [('supplier_rank', '>', 0)])
if not fp or not ups:
    log('2. UPS: OMITIDO (posición %r: %s; proveedores UPS: %s)' % (FP_NO_SUJETO_NAME, bool(fp), len(ups)))
else:
    for p in ups:
        p = p.with_company(company)
        if p.property_account_position_id == fp:
            log('2. UPS: %s ya tiene la posición' % p.name)
        else:
            p.property_account_position_id = fp
            log('2. UPS: %s -> posición «%s»' % (p.name, fp.name))

# 3. DUA / SII ---------------------------------------------------------
j = env['account.journal'].search([('company_id', '=', COMPANY_ID), ('code', '=', DUA_JOURNAL_CODE)], limit=1)
if j:
    if j.sii_enabled:
        j.sii_enabled = False
    log('3. DUA: diario %s ya existe (SII %s)' % (j.code, 'ON' if j.sii_enabled else 'OFF'))
else:
    j = env['account.journal'].create({
        'name': 'IVA importación (DUA, sin SII)', 'code': DUA_JOURNAL_CODE, 'type': 'purchase',
        'company_id': COMPANY_ID, 'sii_enabled': False})
    log('3. DUA: creado diario %s «%s» (sii_enabled=False)' % (j.code, j.name))

# 4. Caja y VISA (decisión de Jorge: solo con CREAR_DIARIOS=1) -------------
for spec, jtype in ((CAJA, 'cash'), (VISA, 'bank')):
    existing = env['account.journal'].search([('company_id', '=', COMPANY_ID), ('code', '=', spec['code'])], limit=1)
    if existing:
        log('4. %s: ya existe el diario %s' % (spec['name'], existing.code))
        continue
    account = es('account.account').with_company(company).search([('code', '=', spec['account'])], limit=1)
    if not CREAR_DIARIOS:
        log('4. %s: NO creado (falta CREAR_DIARIOS=1, decisión de Jorge). Cuenta propuesta %s %s'
            % (spec['name'], spec['account'], account.name if account else '(no existe)'))
        continue
    if not account:
        log('4. %s: OMITIDO, no existe la cuenta %s' % (spec['name'], spec['account']))
        continue
    nj = env['account.journal'].create({
        'name': spec['name'], 'code': spec['code'], 'type': jtype, 'company_id': COMPANY_ID,
        'default_account_id': account.id})
    log('4. %s: creado diario %s tipo %s con cuenta %s' % (spec['name'], nj.code, jtype, account.code))

if APPLY:
    env.cr.commit()
    log('== APLICADO (commit) ==')
else:
    env.cr.rollback()
    log('== SIMULACIÓN: ROLLBACK, nada guardado ==')
