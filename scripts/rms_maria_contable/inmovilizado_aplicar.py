# #21 Perfiles de inmovilizado con cuenta errónea. Idempotente; simula salvo APPLY=1.
# Regla (PGC): amortización acumulada 28x distinta de la cuenta del activo; gasto 68x (nunca 691 deterioro).
import os
APPLY = os.environ.get('APPLY') == '1'
P = env['account.asset.profile'].sudo()
AC = env['account.account'].sudo()

def acc(company, code):
    a = AC.with_company(company).search([('company_ids', 'in', company.id), ('code', '=', code)], limit=1)
    assert a, (company.name, code)
    return a

# (id perfil, campo, código esperado, motivo)
FIXES = [
    (2, 'account_depreciation_id', '280600000', 'era 206000002 (la propia cuenta del activo)'),
    (2, 'account_expense_depreciation_id', '680000000', 'era 681000000 (material, pero es intangible 206)'),
    (60, 'account_expense_depreciation_id', '681000000', 'era 691000001 (pérdidas por deterioro, no amortización)'),
    (78, 'account_depreciation_id', '28150000', 'era 21500000 (la propia cuenta del activo)'),
]
cambios = 0
for pid, field, code, why in FIXES:
    p = P.browse(pid)
    if not p.exists():
        print('SIN PERFIL', pid); continue
    new = acc(p.company_id, code)
    cur = p.with_company(p.company_id)[field]
    if cur == new:
        print('ok  perfil %s %s = %s' % (pid, field, code)); continue
    print('CAMBIO perfil %s (%s) %s: %s -> %s [%s]' % (pid, p.name[:40], field, cur.with_company(p.company_id).code, code, why))
    if APPLY:
        p.write({field: new.id})
    cambios += 1
print('CAMBIOS:', cambios, 'APPLY' if APPLY else 'SIMULACION')
if APPLY:
    env.cr.commit()
else:
    env.cr.rollback()
