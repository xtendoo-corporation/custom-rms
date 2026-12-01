"""Conciliación RMS: modelo de conciliación «Comisiones bancarias» con cuenta 626 en vez de 600. IDEMPOTENTE.

Hallazgo (ensayo 2026-12-01): en todas las compañías el modelo «Comisiones bancarias» (account.reconcile.model)
apunta a la cuenta 600 (compras/mercaderías), por lo que la comisión de un extracto N43 se contabiliza como compra.
Uso (odoo shell; por defecto SIMULA y hace ROLLBACK):
    APPLY=1 odoo shell -d <bd> < aplicar_conciliacion.py
"""
import os

APPLY = bool(os.environ.get('APPLY'))
env = env(context=dict(env.context, lang='es_ES'))
for company in env['res.company'].search([]):
    cenv = env['account.account'].with_company(company)
    models = env['account.reconcile.model'].with_company(company).search(
        [('company_id', '=', company.id), ('name', '=', 'Comisiones bancarias')])
    # 626000000 (cías con plan 9 dígitos) o 62600000 (plan 8 dígitos)
    acc = cenv.search([('code', 'in', ('626000000', '62600000'))], limit=1)
    for m in models:
        if not acc:
            print('%s: OMITIDO, sin cuenta 626' % company.name)
            continue
        wrong = m.line_ids.filtered(lambda l: l.account_id != acc)
        if wrong:
            print('%s: %s -> %s' % (company.name, wrong.mapped('account_id.code'), acc.code))
            wrong.write({'account_id': acc.id})
        else:
            print('%s: ya está (%s)' % (company.name, acc.code))
if APPLY:
    env.cr.commit()
    print('== APLICADO ==')
else:
    env.cr.rollback()
    print('== SIMULACIÓN (rollback) ==')
