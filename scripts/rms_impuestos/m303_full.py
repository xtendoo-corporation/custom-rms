"""303 4T/3T de RMS en la copia: calcula, cuadra con mayor (472/477), confirma, genera asiento de liquidacion y exporta BOE. IDEMPOTENTE (reutiliza ENSAYO)."""
import os
cp = env['res.company'].browse(1); R = env['l10n.es.aeat.mod303.report'].with_company(1)
for per,(ds,de) in {'3T':('2026-07-01','2026-09-30'),'4T':('2026-10-01','2026-12-31')}.items():
    r = R.search([('company_id','=',1),('year','=',2026),('period_type','=',per),('contact_name','=','Ensayo Jorge')], limit=1)
    if not r:
        r = R.create({'company_id':1,'company_vat':cp.vat,'year':2026,'period_type':per,'date_start':ds,'date_end':de,'contact_name':'Ensayo Jorge','contact_phone':'955542111','statement_type':'N','support_type':'T','exonerated_390':'2'})
    if r.state in ('draft','calculated'): r.button_calculate()
    F = {l.field_number: l.amount for l in r.tax_line_ids}
    print('=== 303', per, r.name, r.state, 'resultado [69]', r.casilla_69)
    for k in (7,9,10,11,12,13,14,15,27,28,29,32,33,36,37,45,59,60): print('   [%s]=%s' % (k, F.get(k)))
    # cuadre con el mayor
    bk = {}
    for code in ('472000000','477000000'):
        ac = env['account.account'].with_company(1).search([('code','=',code),('company_ids','in',1)], limit=1)
        g = env['account.move.line'].read_group([('company_id','=',1),('parent_state','=','posted'),('date','>=',ds),('date','<=',de),('account_id','=',ac.id)], ['balance:sum'], [])
        bk[code] = g[0]['balance'] if g else 0
    ded = r.total_deducir; dev = r.total_devengado
    print('   MAYOR 472 deudor =', bk.get('472000000'), ' vs deducible [45] =', round(ded,2), '| MAYOR 477 acreedor =', -(bk.get('477000000') or 0), ' vs devengado [27] =', round(dev,2))
    if r.state == 'calculated':
        r.button_confirm()
    print('   estado', r.state)
    if r.state == 'done' and not r.move_id:
        r.counterpart_account_id = env['account.account'].with_company(1).search([('code','=','470000000')], limit=1) or env['account.account'].with_company(1).search([('code','=like','4700%')], limit=1)
        try:
            r.button_post()
        except Exception as e: print('   button_post FALLO', str(e)[:200])
    if r.move_id:
        print('   ASIENTO liquidacion', r.move_id.name, r.move_id.state, [(l.account_id.code, round(l.debit,2), round(l.credit,2)) for l in r.move_id.line_ids])
    try:
        w = env['l10n.es.aeat.report.export_to_boe'].with_context(active_id=r.id, active_model=r._name).create({})
        w.action_get_file()
        import base64
        raw = base64.b64decode(w.data).decode('latin-1')
        print('   BOE', w.name, len(raw), 'car.; cabecera:', raw[:40].replace('\n',' '))
    except Exception as e: print('   export FALLO', str(e)[:300])
env.cr.commit()
