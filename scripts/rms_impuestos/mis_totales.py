"""Totales del balance y P&G MIS vs mayor (RMS cia 1 y Meyer cia 4) + filtro por analitica. Solo lectura."""
import re
I = env['mis.report.instance']
def tot(inst, pat=r'^(TOTAL|[A-E]\)|[IVX]+\. )'):
    mx = inst.with_company(inst.company_id)._compute_matrix(); out = []
    for row in mx.iter_rows():
        if re.match(pat, row.label or ''):
            v = [c.val for c in row.iter_cells()]
            if v and v[0] not in (None,) and v[0] != 0 and not isinstance(v[0], type(None)): out.append((row.label[:70], v[0]))
    return out
def ledger(cid, like):
    tot_ = 0
    for code in like:
        accs = env['account.account'].with_company(cid).search([('code','=like',code+'%'),('company_ids','in',cid)])
        g = env['account.move.line']._read_group([('company_id','=',cid),('parent_state','=','posted'),('account_id','in',accs.ids),('date','>=','2026-01-01'),('date','<=','2026-12-31')], [], ['balance:sum'])
        tot_ += g[0][0] or 0
    return round(tot_,2)
for nm, cid in (('Balance PYMEs · RMS',1),('Balance Completo · Meyer',4)):
    i = I.search([('name','=',nm)])
    print('==', nm)
    for l, v in tot(i)[:14]: print('   %-72s %15.2f' % (l, v))
for nm, cid in (('P&G PYMEs · RMS',1),('P&G Completo · Meyer',4)):
    i = I.search([('name','=',nm)])
    print('==', nm, 'resultado MIS:', [x for x in tot(i, r'^D\)')], '| mayor 6x+7x 2026:', -ledger(cid, ['6','7']))
# analitica: ¿hay apuntes analiticos?
AL = env['account.analytic.line']
print('lineas analiticas totales:', AL.search_count([]))
g = AL._read_group([('company_id','=',1)], ['account_id'], ['amount:sum'])
for a, s in g[:6]: print('   analitica', a.display_name, round(s,2))
