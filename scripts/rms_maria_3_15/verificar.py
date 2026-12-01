"""Verifica #3 y #15 (con rollback; no deja datos). Ejecutar DESPUÉS de aplicar.py:
    odoo shell -d <bd> --no-http < verificar.py
"""
from odoo import fields
from odoo.exceptions import ValidationError, UserError

co = env['res.company'].browse(1)
env.user.company_ids |= co
env = env(context=dict(env.context, lang='es_ES', allowed_company_ids=[1]))
res = []


def check(name, ok, info=''):
    res.append(ok)
    print('%s %s %s' % ('OK  ' if ok else 'FALLO', name, info))


# ---- #3: factura de proveedor con cuenta 629 sin analítica no se contabiliza; con analítica sí ---------------
partner = env['res.partner'].search([('supplier_rank', '>', 0), ('company_id', 'in', (False, 1))], limit=1)
acc629 = env['account.account'].search([('code', '=', '629000030')], limit=1)
acc600 = env['account.account'].search([('code', '=', '600000001')], limit=1)
analytic = env['account.analytic.account'].search([('code', '=', '15')], limit=1)  # AFIAL (Sage 15)
tax = env['account.tax'].search([('company_id', '=', 1), ('type_tax_use', '=', 'purchase'), ('name', '=', '21% S')], limit=1)


def bill(account, dist):
    return env['account.move'].create({
        'move_type': 'in_invoice', 'partner_id': partner.id, 'invoice_date': fields.Date.today(), 'ref': 'TEST-MARIA-3-%s' % account.code,
        'invoice_line_ids': [(0, 0, {'name': 'test', 'account_id': account.id, 'price_unit': 100, 'quantity': 1,
                                     'tax_ids': [(6, 0, tax.ids)], 'analytic_distribution': dist})]})


m = bill(acc629, False)
try:
    with env.cr.savepoint():
        m.with_context(validate_analytic=True).action_post()  # el botón Confirmar de la vista lo pasa así
    check('#3 gasto 629 SIN analítica se contabiliza', False, '(debería bloquear)')
except (ValidationError, UserError) as e:
    check('#3 gasto 629 SIN analítica queda bloqueada', True, str(e)[:90].replace('\n', ' '))
m = bill(acc629, {str(analytic.id): 100})
m.with_context(validate_analytic=True).action_post()
check('#3 gasto 629 CON analítica (AFIAL) se contabiliza', m.state == 'posted', m.name)
m = bill(acc600, False)
m.with_context(validate_analytic=True).action_post()
check('#3 compra de mercaderías 600 sin analítica NO se bloquea (excluida)', m.state == 'posted', m.name)
inv = env['account.move'].create({'move_type': 'out_invoice', 'partner_id': partner.id, 'invoice_date': fields.Date.today(),
    'invoice_line_ids': [(0, 0, {'name': 'venta', 'price_unit': 10, 'quantity': 1,
                                 'account_id': env['account.account'].search([('code', '=', '700000000')], limit=1).id or acc600.id})]})
inv.with_context(validate_analytic=True).action_post()
check('#3 factura de venta sin analítica no se bloquea', inv.state == 'posted', inv.name)

# ---- #15: gasto de empleado por defecto --------------------------------------------------------------------
emp = env['hr.employee'].search([('company_id', '=', 1)], limit=1)
exp = {  # producto -> (cuenta, [impuestos])
    'Hotel': ('629000003', ['10% S']), 'Avión': ('629000001', ['10% S']), 'Tren': ('629000002', ['10% S']),
    'Comida': ('629000004', ['10% S']), 'Taxi / Uber / Cabify': ('629000030', ['21% S']),
    'Material Oficina': ('629000030', ['21% S']), 'Viaje y alojamiento': ('629000030', ['21% S']),
}
for pname, (code, taxes) in exp.items():
    p = env['product.product'].search([('can_be_expensed', '=', True), '|', ('name', '=', pname), ('product_tmpl_id.name', '=', pname)], limit=1)
    e = env['hr.expense'].create({'name': pname, 'employee_id': emp.id, 'product_id': p.id, 'total_amount_currency': 110 if '10' in taxes[0] else 121,
                                  'payment_mode': 'own_account'})
    ok = e.account_id.code == code and e.tax_ids.mapped('name') == taxes
    check('#15 %s -> %s %s' % (pname, e.account_id.code, e.tax_ids.mapped('name')), ok,
          'base %.2f IVA %.2f total %.2f' % (e.untaxed_amount_currency, e.tax_amount_currency, e.total_amount_currency))
e = env['hr.expense'].create({'name': 'sin producto', 'employee_id': emp.id, 'total_amount_currency': 50, 'payment_mode': 'own_account'})
check('#15 gasto sin producto -> cuenta %s (antes 600 Compras)' % e.account_id.code, e.account_id.code == '629000030')

env.cr.rollback()
print('RESULTADO: %s (%d/%d)' % ('TODO OK' if all(res) else 'HAY FALLOS', sum(res), len(res)))
