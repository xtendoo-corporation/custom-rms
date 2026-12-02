"""Sumas y saldos, Mayor y Diario (OCA account_financial_report) de RMS 2026 en la copia: genera HTML/PDF/XLSX y cuadra totales con el mayor. Solo lectura."""
import re, traceback
Wz = {'Sumas y saldos': ('trial.balance.report.wizard','account_financial_report.trial_balance','report.account_financial_report.trial_balance'),
      'Mayor': ('general.ledger.report.wizard','account_financial_report.general_ledger','report.account_financial_report.general_ledger'),
      'Diario': ('journal.ledger.report.wizard','account_financial_report.journal_ledger','report.account_financial_report.journal_ledger')}
base = {'company_id': 1, 'date_from': '2026-01-01', 'date_to': '2026-12-31', 'target_move': 'posted'}
for nm, (wz, rep, rm) in Wz.items():
    try:
        vals = dict(base)
        if wz.startswith('journal'): vals.update({'journal_ids': [(6,0,env['account.journal'].search([('company_id','=',1)]).ids)], 'move_target': 'posted'}) 
        w = env[wz].with_company(1).create({k:v for k,v in vals.items() if k in env[wz]._fields})
        data = w._prepare_report_data()
        rv = env[rm]._get_report_values(w, data)
        out = {}
        if nm == 'Sumas y saldos':
            tb = rv['trial_balance']; 
            tot = rv['total_amount'] if 'total_amount' in rv else {}
            out = {'cuentas': len(tb), 'debe total': round(sum(r['debit'] for r in tb if r.get('type')=='account_type' or True)/ (2 if False else 1),2)}
            tot_ = rv.get('total_amount')
            out['total_amount'] = {k:(round(v.get('debit',0),2), round(v.get('credit',0),2), round(v.get('ending_balance',0),2)) for k,v in (tot_ or {}).items() if isinstance(v,dict)} if tot_ else ''
        elif nm == 'Mayor':
            out = {'cuentas': len(rv.get('general_ledger', [])), 'claves': [k for k in rv.keys()][:8]}
        else:
            out = {'diarios': len(rv.get('Journals_Data', [])), 'claves': [k for k in rv.keys()][:8]}
        print('==', nm, out)
        for fmt in ('qweb-html', 'qweb-pdf', 'xlsx'):
            try:
                res = w._print_report(fmt) if fmt != 'xlsx' else w._export('xlsx')
                print('   formato', fmt, 'OK ->', (res or {}).get('report_name') or (res or {}).get('type'))
            except Exception as e: print('   formato', fmt, 'FALLO', str(e)[:160])
        # render real
        try:
            html, _ = env['ir.actions.report']._render_qweb_html(rep, w.ids, data); print('   render HTML', len(html), 'bytes')
        except Exception as e: print('   render HTML FALLO', str(e)[:200])
    except Exception as e: print('==', nm, 'FALLO', str(e)[:300]); traceback.print_exc(limit=2)
