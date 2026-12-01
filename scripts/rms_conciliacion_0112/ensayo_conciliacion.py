"""Ensayo J1/M14/M16/J4-J6 en una COPIA local de RMS (odoo shell). No tocar servidor. Imprime evidencias con prefijo EV."""
import base64, os
env = env(context=dict(env.context, lang='es_ES', allowed_company_ids=[1, 2]))
HERE = os.environ.get('ASSETS', '/tmp/assets')
def ev(*a): print('EV', *a)
def imp(journal, fname):
    f = base64.b64encode(open(os.path.join(HERE, fname), 'rb').read())
    w = env['account.statement.import'].with_context(journal_id=journal.id).create({'statement_file': f, 'statement_filename': fname})
    w.import_file_button()
    st = env['account.bank.statement'].search([('journal_id', '=', journal.id)], order='id desc', limit=1)
    ev('IMPORT N43', fname, '->', st.name, 'saldo ini', st.balance_start, 'saldo fin', st.balance_end_real)
    for l in st.line_ids: ev('  línea', l.date, l.amount, l.payment_ref)
    return st
def rec_line_with(line, mlines, label):
    line._add_account_move_line(mlines)
    d = line.reconcile_data_info
    ev('  ', label, [(x['name'], x['amount'], x['kind']) for x in d['data']], 'can_reconcile', d['can_reconcile'])
    line.reconcile_bank_line()
    ev('  ', label, 'conciliada =', line.is_reconciled, [(l.account_id.code, l.debit, l.credit) for l in line.move_id.line_ids])
def rec_model(line, model, label):
    line.manual_model_id = False; line.manual_model_id = model; line._onchange_manual_model_id()
    line.reconcile_bank_line()
    ev('  ', label, 'conciliada =', line.is_reconciled, [(l.account_id.code, l.debit, l.credit) for l in line.move_id.line_ids])

# ---- Compañía 1: pagaré (J4) ---------------------------------------------------
c1 = env['res.company'].browse(1); A = env['account.account']
J = env['account.journal']
caixa = J.search([('company_id', '=', 1), ('code', '=', 'CAI1')])
ev('Diario CAI1 cuenta', caixa.default_account_id.code, caixa.default_account_id.name)
pag = J.search([('company_id', '=', 1), ('code', '=', 'PAGAR')])
a431 = A.with_company(c1).search([('code', '=', '431000000')])
if not pag:
    pag = J.create({'name': 'Pagarés recibidos (cartera)', 'code': 'PAGAR', 'type': 'bank', 'company_id': 1,
                    'default_account_id': a431.id, 'sii_enabled': False})
ml = pag.inbound_payment_method_line_ids[:1]
ml.payment_account_id = a431
ev('J4 diario', pag.code, 'cuenta outstanding cobros', ml.payment_account_id.code, ml.payment_account_id.name)
cust = env['res.partner'].search([('customer_rank', '>', 0), ('country_id.code', '=', 'ES'), ('company_id', 'in', (False, 1))], limit=1)
sale = J.search([('company_id', '=', 1), ('type', '=', 'sale'), ('code', '=', 'A')], limit=1)
inv = env['account.move'].create({'move_type': 'out_invoice', 'partner_id': cust.id, 'journal_id': sale.id, 'invoice_date': '2026-11-20',
    'invoice_line_ids': [(0, 0, {'name': 'Servicio prueba pagaré', 'quantity': 1, 'price_unit': 1000.0,
        'account_id': A.with_company(c1).search([('code', '=', '700000000')]).id})]})
ev('J4 factura cliente', cust.name, inv.partner_id.id, 'FP', inv.fiscal_position_id.name, 'IVA', inv.invoice_line_ids.tax_ids.mapped('name'), 'total', inv.amount_total)
inv.action_post()
inv_total = inv.amount_total
pay = env['account.payment.register'].with_context(active_model='account.move', active_ids=inv.ids).create({
    'journal_id': pag.id, 'payment_date': '2026-11-20', 'amount': inv_total, 'communication': 'PAGARE 0001 vto 01/12/2026'})._create_payments()
ev('J4 RECEPCIÓN pagaré: pago', pay.name, pay.state, [(l.account_id.code, l.debit, l.credit) for l in pay.move_id.line_ids], 'factura', inv.payment_state)

# ---- J1/M14: N43 Caixabank ·4941 --------------------------------------------------
ev('J1 N43 Caixabank EUR ·4941')
st = imp(caixa, 'extracto_prueba_CAI1.n43')
lines = {k: [l for l in st.line_ids if k in l.payment_ref][0] for k in ('0007', '0001', 'COMISION', 'PAGARE')}
for k in ('0007', '0001'):
    m = env['account.move'].search([('name', '=', 'FACTU/2026/11/' + k)])
    lines[k].partner_id = m.partner_id
    rec_line_with(lines[k], m.line_ids.filtered(lambda l: l.account_id.account_type == 'liability_payable'), 'pago proveedor ' + m.name)
    ev('  ', m.name, m.payment_state)
rec_model(lines['COMISION'], env['account.reconcile.model'].search([('company_id', '=', 1), ('name', '=', 'Comisiones bancarias')]), 'comisión')
# J5 cobro al vencimiento: casar con el apunte 431 del pagaré
l431 = pay.move_id.line_ids.filtered(lambda l: l.account_id == a431)
lines['PAGARE'].partner_id = cust
rec_line_with(lines['PAGARE'], l431, 'J5 COBRO pagaré al vencimiento')
ev('J5 factura', inv.payment_state, 'saldo 431 =', sum(env['account.move.line'].search([('account_id', '=', a431.id), ('parent_state', '=', 'posted')]).mapped('balance')))

# ---- J6: cuota hipoteca ET (compañía 2) ---------------------------------------
ev('J6 cuota hipoteca ET')
et = J.search([('company_id', '=', 2), ('code', '=', 'SAN1')])
ev('  diario ET SAN1 cuenta', et.default_account_id.code, et.default_account_id.name)
st2 = imp(et, 'extracto_prueba_ET_SAN1.n43')
cuota = [l for l in st2.line_ids if 'CUOTA' in l.payment_ref][0]; com = [l for l in st2.line_ids if 'COMISION' in l.payment_ref][0]
a520 = A.with_company(2).search([('code', '=', '520000008')]); a662 = A.with_company(2).search([('code', '=', '662300003')])
m = env['account.reconcile.model'].create({'name': 'TMP cuota hipoteca', 'company_id': 2, 'trigger': 'manual', 'line_ids': [
    (0, 0, {'account_id': a520.id, 'amount_type': 'fixed', 'amount_string': '7237.91'}),
    (0, 0, {'account_id': a662.id, 'amount_type': 'percentage', 'amount_string': '100'})]})
rec_model(cuota, m, 'cuota 11/11/2026 (capital 7.237,91 + intereses 4.896,74)')
m.unlink()
rec_model(com, env['account.reconcile.model'].search([('company_id', '=', 2), ('name', '=', 'Comisiones bancarias')]), 'comisión ET')
d108 = env['account.move'].browse(108)
ev('  cuota en borrador 108 sigue en', d108.state, '(duplicaría la cuota si se contabiliza además del extracto)')
if os.environ.get('APPLY'):
    env.cr.commit(); ev('== APLICADO ==')
else:
    env.cr.rollback(); ev('== ROLLBACK ==')
