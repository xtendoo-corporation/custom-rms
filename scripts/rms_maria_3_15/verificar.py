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
    ok = bool(ok)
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
try:
    with env.cr.savepoint():
        m.with_context(validate_analytic=True).action_post()
    check('#3 compra 600 SIN analítica se contabiliza', False, '(debería bloquear)')
except (ValidationError, UserError) as e:
    check('#3 compra 600 SIN analítica queda bloqueada (ahora incluida)', True, str(e)[:60].replace('\n', ' '))
m = bill(acc600, {str(analytic.id): 100})
m.with_context(validate_analytic=True).action_post()
check('#3 compra 600 CON analítica se contabiliza', m.state == 'posted', m.name)
acc700 = env['account.account'].search([('code', '=', '700000000')], limit=1)


def sale(dist):
    return env['account.move'].create({'move_type': 'out_invoice', 'partner_id': partner.id, 'invoice_date': fields.Date.today(),
        'invoice_line_ids': [(0, 0, {'name': 'venta', 'price_unit': 10, 'quantity': 1, 'account_id': acc700.id, 'analytic_distribution': dist})]})


inv = sale(False)
try:
    with env.cr.savepoint():
        inv.with_context(validate_analytic=True).action_post()
    check('#3 venta 700 SIN analítica se contabiliza', False, '(debería bloquear)')
except (ValidationError, UserError) as e:
    check('#3 factura de venta 7xx SIN analítica queda bloqueada', True, str(e)[:60].replace('\n', ' '))
inv = sale({str(analytic.id): 100})
inv.with_context(validate_analytic=True).action_post()
check('#3 factura de venta 7xx CON analítica se contabiliza', inv.state == 'posted', inv.name)

# ---- #4/#5: analíticas de proyecto archivadas, proyectos y horas intactos ----------------------------------------
AA = env['account.analytic.account']
Project = env['project.project'].with_context(active_test=False)
offered = AA.search([('root_plan_id', '=', env['account.analytic.plan'].search([], limit=1).id)])  # lo que ofrece el selector de distribución (solo activas)
auto = Project.search([('account_id', '!=', False)]).mapped('account_id')
KEEP = ('Interno', 'Internal', 'Calendario fiscal-contable')
check('#4 selector ofrece las 15 de Sage (ids 28-42 por código 1-15)',
      len(offered.filtered(lambda a: a.code and a.code.isdigit() and 1 <= int(a.code) <= 15)) == 15)
check('#4 selector ofrece las FORM-*', len(offered.filtered(lambda a: a.name.startswith('FORM-'))) == 4)
leaked = offered & auto.filtered(lambda a: a.project_ids[:1].name not in KEEP)
check('#4 el selector NO ofrece ninguna cuenta automática de proyecto (salvo Interno/Internal/Calendario)', not leaked, leaked.mapped('name'))
for n in ('Escuela Cursos', 'Sala In', 'Equipo DEMO'):
    a = Project.search([('name', 'like', n)]).account_id
    check('#4 solapada «%s» archivada y no ofrecida' % n, a and not any(a.mapped('active')))
kept = auto.filtered(lambda a: a.project_ids[:1].name in KEEP)
check('#4 Interno/Internal/Calendario siguen activas (%d)' % len(kept), kept and all(kept.mapped('active')))
check('#4 ninguna cuenta archivada tiene líneas analíticas',
      not env['account.analytic.line'].search_count([('account_id', 'in', auto.filtered(lambda a: not a.active).ids)]))
check('#4 las 40 horas de «Interno» (RMS) siguen en su cuenta',
      env['account.analytic.line'].search_count([('account_id', '=', Project.search([('name', '=', 'Interno'), ('company_id', '=', 1)]).account_id.id)]) >= 40)
p = Project.search([('name', '=', 'Marketing')], limit=1)  # proyecto con cuenta archivada: se sigue leyendo y editando
p.write({'description': p.description or False})
check('#4 proyecto con cuenta archivada se lee y guarda', p.account_id and not p.account_id.active and p.task_count > 0, '%d tareas' % p.task_count)
pi = Project.search([('name', '=', 'Interno'), ('company_id', '=', 1)], limit=1)
t = env['project.task'].create({'name': 'TEST horas', 'project_id': pi.id})
emp1 = env['hr.employee'].search([('company_id', '=', 1)], limit=1)
ts = env['account.analytic.line'].create({'name': 'test', 'project_id': pi.id, 'task_id': t.id, 'employee_id': emp1.id, 'unit_amount': 1})
check('#4 se pueden imputar horas en «Interno» (cuenta activa)', ts.account_id == pi.account_id and pi.account_id.active)
sage = AA.with_context(active_test=False).search([('code', 'in', [str(i) for i in range(1, 16)])])
check('#5 las 15 analíticas de Sage son comunes (company_id vacío)', len(sage) == 15 and not sage.company_id, len(sage))
check('#5 FORM-* comunes', not AA.search([('name', 'like', 'FORM-')]).company_id)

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
