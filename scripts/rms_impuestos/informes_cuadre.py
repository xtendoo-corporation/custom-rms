g = env['account.move.line']._read_group([('company_id','=',1),('parent_state','=','posted'),('date','>=','2026-01-01'),('date','<=','2026-12-31')], [], ['debit:sum','credit:sum','__count'])
print('mayor SQL: debe', round(g[0][0],2), 'haber', round(g[0][1],2), 'apuntes', g[0][2])
w = env['trial.balance.report.wizard'].with_company(1).create({'company_id':1,'date_from':'2026-01-01','date_to':'2026-12-31','target_move':'posted'})
rv = env['report.account_financial_report.trial_balance']._get_report_values(w, w._prepare_report_data())
tb = rv['trial_balance']
print('sumas y saldos: debe', round(sum(r['debit'] for r in tb),2), 'haber', round(sum(r['credit'] for r in tb),2), 'saldo inicial', round(sum(r['initial_balance'] for r in tb),2), 'final', round(sum(r['ending_balance'] for r in tb),2))
wj = env['journal.ledger.report.wizard'].with_company(1).create({'company_id':1,'date_from':'2026-01-01','date_to':'2026-12-31','move_target':'posted','journal_ids':[(6,0,env['account.journal'].search([('company_id','=',1)]).ids)]})
rj = env['report.account_financial_report.journal_ledger']._get_report_values(wj, wj._prepare_report_data())
print('diario claves', list(rj.keys())[:14])
for k in ('Journal_Ledgers','Moves','journal_ledgers'):
    if k in rj: print('diario', k, len(rj[k]))
print('diario: debe', rj.get('total_debit', ''), 'haber', rj.get('total_credit',''), [k for k in rj if 'total' in k.lower()])
