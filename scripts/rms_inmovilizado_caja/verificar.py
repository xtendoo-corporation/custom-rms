"""Verificación REAL (lee la BD) de aplicar.py. Hace ROLLBACK de lo que cree (factura de prueba). Sale con error si algo falla.
    ./run.sh <bd> verify
"""
import csv
import os
import re
from datetime import date

PCT_CSV = os.environ.get('PCT_CSV', '/tmp/porcentajes_inmovilizado.csv')
fails = []


def check(cond, msg):
    print(('OK   ' if cond else 'FAIL ') + msg)
    if not cond:
        fails.append(msg)


Profile = env['account.asset.profile'].with_context(active_test=False)
Imd = env['ir.model.data']
XID_RE = re.compile(r'_assetprof_(\d+)_([a-z0-9]+)_(\d+)$')
tabla = {(int(r['company_id']), r['cuenta_activo'], r['cuenta_amortizacion']): r
         for r in csv.DictReader(open(PCT_CSV, encoding='utf-8'))}

# 1. porcentajes ---------------------------------------------------------------------------
profs1 = Profile.search([('company_id', '=', 1)])
check(len(profs1) == 64, 'RMS tiene 64 perfiles de inmovilizado (hay %d)' % len(profs1))
mal, sin_pct, centcien = [], [], []
for p in Profile.search([]):
    imd = Imd.search([('model', '=', 'account.asset.profile'), ('res_id', '=', p.id), ('module', '=', 'sage_mig')], limit=1)
    m = XID_RE.search(imd.name or '')
    row = tabla.get((p.company_id.id, m.group(1), m.group(2))) if m else None
    if not row and m and m.group(2) == 'terrenos':
        row = next((v for k, v in tabla.items() if k[0] == p.company_id.id and k[1] == m.group(1)), None)
    if not row or not row['pct_anual']:
        sin_pct.append(p)
        if abs(p.annual_percentage - 100) > 1e-9:
            mal.append((p.id, 'sin % en Excel pero cambiado a %s' % p.annual_percentage))
        continue
    pct = float(row['pct_anual'])
    factor = p.METHOD_PERIOD_MAPPING.get(p.method_period, 12) / 12.0
    if abs(p.annual_percentage - pct) > 1e-6 or abs(p.method_percentage - pct * factor) > 1e-5:
        mal.append((p.id, 'annual %s method %s esperado %s' % (p.annual_percentage, p.method_percentage, pct)))
    if abs(p.annual_percentage - 100) < 1e-9:
        centcien.append(p.id)
check(not mal, '%% anual de cada perfil = columna H del Excel (errores: %s)' % mal[:5])
check(all(p.company_id.id == 5 and 'Terrenos' in p.name for p in sin_pct), 'perfiles sin %% en el Excel (solo terrenos, no tocados): %s' % [(p.id, p.name) for p in sin_pct])
check(not [i for i in centcien if Profile.browse(i).company_id.id == 1], 'ningún perfil de RMS sigue al 100 %')
p1 = profs1.filtered(lambda p: p.account_asset_id.with_company(1).code == '217000014')[:1]

# 2. cuentas ---------------------------------------------------------------------------------
A = env['account.account'].with_context(active_test=False)
for cid in (1, 2, 3):
    c = env['res.company'].browse(cid)
    a3 = A.with_company(c).search([('code', '=', '600000300'), ('company_ids', 'in', cid)])
    a1 = A.with_company(c).search([('code', '=', '600000100'), ('company_ids', 'in', cid)])
    check(len(a3) == 1 and a3.account_type == 'expense' and a3.active, 'cia %s: 600000300 existe una vez, gasto, activa (%s)' % (cid, a3.with_context(lang='es_ES').name))
    check(len(a1) == 1, 'cia %s: 600000100 aranceles existe (%s)' % (cid, a1.name))
for cid in (4, 5, 6, 7, 8):
    check(not A.with_company(cid).search([('code', '=', '600000300'), ('company_ids', 'in', cid)]), 'cia %s: sin 600000300 (no tiene 600000100)' % cid)

# 3. diarios de caja -------------------------------------------------------------------------------
esperado = {(1, '570000000'): 'CAJA', (1, '570000001'): 'CMAD', (1, '570000002'): 'CDIR', (1, '570000004'): 'CGBP',
            (5, '57000000'): 'CAJA', (8, '57000000'): 'CAJA'}
for company in env['res.company'].search([]):
    for acc in A.with_company(company).search([('code', '=like', '570%'), ('company_ids', 'in', company.id)]):
        js = env['account.journal'].search([('company_id', '=', company.id), ('default_account_id', '=', acc.id)])
        if (company.id, acc.code) in esperado:
            check(len(js) == 1 and js.type == 'cash' and js.code == esperado[(company.id, acc.code)],
                  'cia %s %s tiene diario efectivo %s' % (company.id, acc.code, js.mapped('code')))
        else:
            check(not js, 'cia %s %s sin uso: sin diario (%s)' % (company.id, acc.code, js.mapped('code')))
check(not env['account.journal'].search([('name', 'ilike', 'visa')]), 'no hay diario VISA')

# 4. factura de compra de inmovilizado -> ficha automática (rollback) -----------------------------------
company = env['res.company'].browse(1)
env = env(context=dict(env.context, allowed_company_ids=[1]))
prof = p1 or profs1[:1]
partner = env['res.partner'].search([('supplier_rank', '>', 0)], limit=1)
tax = env['account.tax'].search([('company_id', '=', 1), ('type_tax_use', '=', 'purchase'), ('amount', '=', 21)], limit=1)
journal = env['account.journal'].search([('company_id', '=', 1), ('type', '=', 'purchase')], limit=1)
n_assets = env['account.asset'].search_count([])
move = env['account.move'].create({
    'move_type': 'in_invoice', 'partner_id': partner.id, 'company_id': 1, 'journal_id': journal.id,
    'invoice_date': date(2026, 12, 1), 'date': date(2026, 12, 1), 'ref': 'TEST-INMOV-1',
    'invoice_line_ids': [(0, 0, {'name': 'Portátil de prueba', 'quantity': 1, 'price_unit': 1200.0,
                                 'account_id': prof.account_asset_id.id, 'asset_profile_id': prof.id,
                                 'tax_ids': [(6, 0, tax.ids)]})]})
line = move.invoice_line_ids
check(line.asset_profile_id == prof, 'línea de factura con perfil %s (%s%% anual)' % (prof.id, prof.annual_percentage))
move.action_post()
check(move.state == 'posted', 'factura contabilizada')
asset = line.asset_id
check(bool(asset), 'se genera la ficha de inmovilizado al contabilizar (asset_id=%s)' % asset.id)
if asset:
    print('     ficha: %s | perfil %s | valor %.2f | %% anual %s | periodicidad %s | estado %s' % (
        asset.name, asset.profile_id.id, asset.purchase_value, asset.annual_percentage, asset.method_period, asset.state))
    check(asset.profile_id == prof and abs(asset.annual_percentage - prof.annual_percentage) < 1e-9,
          'la ficha hereda el %% anual del perfil (%s)' % asset.annual_percentage)
    check(abs(asset.purchase_value - 1200.0) < 0.01, 'valor de compra 1200,00')
    if asset.state == 'draft':
        asset.validate()
    lines = asset.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate')
    check(len(lines) > 0, 'cuadro de amortización generado (%d cuotas)' % len(lines))
    total = sum(lines.mapped('amount'))
    check(abs(total - 1200.0) < 0.02, 'las cuotas suman el valor del activo (%.2f)' % total)
    first = lines.sorted('line_date')[0]
    print('     1ª cuota %s: %.2f (esperado anual %.2f)' % (first.line_date, first.amount, 1200.0 * prof.annual_percentage / 100.0))
    check(first.amount <= 1200.0 * prof.annual_percentage / 100.0 + 0.01, 'la 1ª cuota no supera el % anual del perfil')
env.cr.rollback()
check(env['account.asset'].search_count([]) == n_assets, 'rollback: la factura/ficha de prueba no queda en la BD')

print('== %s' % ('TODO OK' if not fails else 'FALLOS: %d' % len(fails)))
if fails:
    raise SystemExit(1)
