# #22 Gastos de empleado (hr.expense) hasta el pago: no requiere configuración adicional.
# Las cuentas/IVA de los productos de gasto las pone scripts/rms_maria_3_15 (#15, ya aplicado en rms-contabilidad).
# Este script solo comprueba que ese prerrequisito está en la BD y avisa si no. Idempotente: 0 cambios.
co = env['res.company'].browse(1)
bad = [p.name for p in env['product.product'].sudo().with_company(co).search([('can_be_expensed', '=', True), ('company_id', 'in', (False, 1))])
       if not p.with_company(co).property_account_expense_id.code or not p.with_company(co).property_account_expense_id.code.startswith('629')]
print('PREREQUISITO #15 (cuenta 629 en productos de gasto):', 'OK' if not bad else 'FALTA en %s' % bad)
print('CAMBIOS: 0')
env.cr.rollback()
