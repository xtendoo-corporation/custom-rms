# #19 Landed costs: método de coste MEDIO (decisión Dani 1-dic) + productos de coste en destino. Idempotente; simula salvo APPLY=1.
# NO decide: valoración periódica/automática, transporte (624 vs a coste), reparto por defecto, IVA de aranceles/plástico.
import os
APPLY = os.environ.get('APPLY') == '1'
cambios = 0
AC = env['account.account'].sudo()
# 1) cuentas 600000300 «Impuesto al plástico» (misma definición que feat/rms-inmovilizado-caja; ET y RJB las tienen con 600000100)
for cid in (1, 2, 3):
    co = env['res.company'].browse(cid)
    if AC.with_company(co).search([('company_ids', 'in', cid), ('code', '=', '600000300')], limit=1):
        print('ok  cuenta 600000300 cía', cid); continue
    ref = AC.with_company(co).search([('company_ids', 'in', cid), ('code', '=', '600000100')], limit=1)
    print('CAMBIO crear cuenta 600000300 cía', cid)
    cambios += 1
    if APPLY:
        AC.with_company(co).create({'code': '600000300', 'name': 'Impuesto al plástico', 'account_type': ref.account_type,
                                    'company_ids': [(6, 0, [cid])], 'reconcile': False})
# 2) método de coste medio en todas las categorías (todas las compañías)
n = 0
for co in env['res.company'].search([]):
    cats = env['product.category'].sudo().with_company(co).search([])
    for cat in cats.filtered(lambda c: c.property_cost_method != 'average'):
        n += 1
        if APPLY:
            cat.property_cost_method = 'average'
print('categorías (cía x categoría) pasadas a coste medio:', n)
cambios += n
# 3) productos de coste en destino (cía 1)
if APPLY:
    env.flush_all()
co1 = env['res.company'].browse(1)
for name, code in (('Aranceles aduaneros', '600000100'), ('Impuesto al plástico', '600000300')):
    acc = AC.with_company(co1).search([('company_ids', 'in', 1), ('code', '=', code)], limit=1)
    p = env['product.template'].sudo().with_company(co1).search([('name', '=', name), ('landed_cost_ok', '=', True)], limit=1)
    if p:
        if acc and p.with_company(co1).property_account_expense_id != acc and APPLY:
            p.property_account_expense_id = acc.id; cambios += 1; print('CAMBIO cuenta de gasto de', name)
        else:
            print('ok  producto', name)
        continue
    print('CAMBIO crear producto', name, '->', code, '(existe cuenta)' if acc else '(CUENTA NO EXISTE: aplicar con APPLY=1)')
    cambios += 1
    if APPLY:
        p = env['product.template'].sudo().with_company(co1).create({
            'name': name, 'type': 'service', 'landed_cost_ok': True, 'split_method_landed_cost': 'by_current_cost_price',
            'company_id': 1, 'purchase_ok': True, 'sale_ok': False, 'supplier_taxes_id': [(5, 0, 0)], 'taxes_id': [(5, 0, 0)]})
        p.with_company(co1).property_account_expense_id = acc.id
print('CAMBIOS:', cambios, 'APPLY' if APPLY else 'SIMULACION')
if APPLY: env.cr.commit()
else: env.cr.rollback()
