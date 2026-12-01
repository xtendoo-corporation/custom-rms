# Verifica #14 (rollback): cargo mensual de la VISA en el extracto del banco, desglosado contra facturas de proveedores/acreedores.
# Sin diario VISA propio (decisión Jorge 1-dic): conciliación bancaria estándar (OCA account_reconcile_oca).
import datetime
res = []
def chk(n, c): res.append(bool(c)); print(('OK  ' if c else 'FALLA ') + n)
co = env['res.company'].browse(1)
env = env(context=dict(env.context, allowed_company_ids=[1]))
cc = lambda l: l.account_id.with_company(co).code
J = env['journal' if False else 'account.journal'].sudo()
bank = J.search([('company_id', '=', 1), ('code', '=', 'CAI1')])
chk('diario banco CAI1 con cuenta propia 572009001 (no 572000000 TARJETAS)', bank.default_account_id.with_company(co).code == '572009001')
chk('no existe diario VISA propio', not J.search([('company_id', '=', 1), '|', ('code', 'ilike', 'VISA'), ('name', 'ilike', 'visa')]))
today = datetime.date(2026, 12, 1)
prov = env['res.partner'].sudo().search([('supplier_rank', '>', 0), ('country_id.code', '=', 'ES'), ('company_id', 'in', (False, 1))], limit=4)
compra = J.search([('company_id', '=', 1), ('type', '=', 'purchase')], limit=1)
exp = lambda code: env['account.account'].sudo().with_company(co).search([('company_ids', 'in', 1), ('code', '=', code)], limit=1)
tx = lambda n: env['account.tax'].sudo().search([('company_id', '=', 1), ('name', '=', n), ('type_tax_use', '=', 'purchase')], limit=1)
cargas = [(prov[0], '629000003', '10% S', 100.0), (prov[1], '629000004', '10% S', 50.0), (prov[2], '629000030', '21% S', 200.0), (prov[3], '629000030', '21% S', 30.0)]
facts = env['account.move']
for i, (p, ac, t, base) in enumerate(cargas):
    facts |= env['account.move'].sudo().with_company(co).create({'move_type': 'in_invoice', 'partner_id': p.id, 'journal_id': compra.id, 'invoice_date': today, 'ref': 'VISA-%d' % i,
        'invoice_line_ids': [(0, 0, {'name': 'Gasto pagado con VISA', 'quantity': 1, 'price_unit': base, 'account_id': exp(ac).id, 'tax_ids': [(6, 0, tx(t).ids)]})]})
facts.action_post()
total = round(sum(facts.mapped('amount_total')), 2)
print('   4 facturas de proveedores distintos, total', total, [(f.partner_id.name[:20], f.amount_total) for f in facts])
st = env['account.bank.statement'].sudo().with_company(co).create({'name': 'EXT-VISA-PRUEBA', 'journal_id': bank.id, 'date': today, 'balance_start': 0.0, 'balance_end_real': -total})
line = env['account.bank.statement.line'].sudo().with_company(co).create({'statement_id': st.id, 'journal_id': bank.id, 'date': today, 'payment_ref': 'LIQUIDACION TARJETA VISA 1234', 'amount': -total})
chk('un solo movimiento en el extracto por el total de la VISA', len(st.line_ids) == 1 and line.amount == -total)
pay = facts.line_ids.filtered(lambda l: l.account_id.account_type == 'liability_payable')
for pl in pay: line._add_account_move_line(pl)   # el usuario las va añadiendo una a una en la pantalla
d = line.reconcile_data_info
chk('el widget acepta las 4 facturas de proveedores distintos y puede conciliar (%s)' % [(x['name'], x['amount']) for x in d['data']], d['can_reconcile'])
line.reconcile_bank_line()
facts.invalidate_recordset()
chk('línea conciliada', line.is_reconciled)
chk('las 4 facturas quedan pagadas', all(f.payment_state in ('paid', 'in_payment') for f in facts))
mv = line.move_id
print('   asiento:', mv.name, [(cc(l), round(l.balance, 2), l.partner_id.name[:18] if l.partner_id else '') for l in mv.line_ids])
chk('asiento: Cr banco 572009001 por el total, Dr 400/410 por cada proveedor (partner de cada factura)', abs(sum(l.balance for l in mv.line_ids if cc(l) == '572009001') + total) < .01 and {l.partner_id.id for l in mv.line_ids if cc(l) in ('400000000', '410000000')} == set(facts.partner_id.ids))
chk('saldo del extracto = saldo del diario (cuenta 572009001 con -total)', abs(st.balance_end_real + total) < .01)
# parcial: cargo mayor que las facturas pendientes (p. ej. comisión de la tarjeta) -> queda con diferencia
f2 = env['account.move'].sudo().with_company(co).create({'move_type': 'in_invoice', 'partner_id': prov[0].id, 'journal_id': compra.id, 'invoice_date': today, 'ref': 'VISA-X',
    'invoice_line_ids': [(0, 0, {'name': 'x', 'quantity': 1, 'price_unit': 100.0, 'account_id': exp('629000030').id, 'tax_ids': [(6, 0, tx('21% S').ids)]})]}); f2.action_post()
l2 = env['account.bank.statement.line'].sudo().with_company(co).create({'journal_id': bank.id, 'date': today, 'payment_ref': 'CARGO VISA con comision', 'amount': -(f2.amount_total + 1.5)})
l2._add_account_move_line(f2.line_ids.filtered(lambda l: l.account_id.account_type == 'liability_payable')[:1])
d2 = l2.reconcile_data_info
print('   con diferencia 1,50:', [(x['name'], x['amount'], x['kind']) for x in d2['data']], 'can_reconcile', d2['can_reconcile'])
chk('con diferencia (1,50) NO concilia en silencio: queda línea de suspense', (not d2['can_reconcile']) and any(x['kind'] == 'suspense' for x in d2['data']))
# NOTA: aplicar el modelo «Comisiones bancarias» sobre la diferencia desde ORM descarta la factura ya añadida (el estado del widget
# vive en reconcile_data_info del cliente); no se da por probado por ORM. Hay que probarlo en pantalla (pregunta abierta en el informe).
env.cr.rollback()
print('RESULTADO:', 'TODO OK (%d/%d)' % (sum(res), len(res)) if all(res) else 'HAY FALLOS (%d/%d)' % (sum(res), len(res)))
