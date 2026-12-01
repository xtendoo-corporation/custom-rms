"""M16 punteo de mayores (copia local). Asiento manual de pago contra 410 + punteo con la factura abierta usando account_reconcile_oca."""
env = env(context=dict(env.context, lang='es_ES', allowed_company_ids=[1]))
def ev(*a): print('EV', *a)
A = env['account.account']; J = env['account.journal']
bill = env['account.move'].search([('name', '=', 'FACTU/2026/11/0002')])
ev('M16 factura abierta', bill.name, bill.partner_id.name, bill.amount_residual, bill.payment_state)
payable = bill.line_ids.filtered(lambda l: l.account_id.account_type == 'liability_payable')
vario = J.search([('company_id', '=', 1), ('code', '=', 'Vario')], limit=1)
pend = A.search([('code', '=', '572003000')])  # «Pagos pendientes» (cuenta puente que usa Jorge)
pay = env['account.move'].create({'move_type': 'entry', 'journal_id': vario.id, 'date': '2026-12-01', 'ref': 'Pago manual ensayo punteo',
    'line_ids': [(0, 0, {'account_id': payable.account_id.id, 'partner_id': bill.partner_id.id, 'debit': bill.amount_residual, 'name': 'Pago'}),
                 (0, 0, {'account_id': pend.id, 'credit': bill.amount_residual, 'name': 'Pago'})]})
pay.action_post()
pl = pay.line_ids.filtered(lambda l: l.account_id == payable.account_id)
ev('Asiento manual', pay.name, [(l.account_id.code, l.debit, l.credit) for l in pay.line_ids], 'apunte 410 sin puntear:', not pl.reconciled)
R = env['account.account.reconcile'].search([('account_id', '=', payable.account_id.id), ('partner_id', '=', bill.partner_id.id)], limit=1)
ev('Pantalla punteo (account.account.reconcile)', R.name, R.partner_id.name, R.is_reconciled)
R._add_account_move_line(payable); R._add_account_move_line(pl)
ev('Datos punteo', [(x['name'], x['amount']) for x in R.reconcile_data_info['data']])
R.reconcile()
ev('Resultado: factura', bill.payment_state, 'residual', bill.amount_residual, '| apunte puntead0', pl.reconciled, 'full_reconcile', bool(pl.full_reconcile_id))
env.cr.commit()
