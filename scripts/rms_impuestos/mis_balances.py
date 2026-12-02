"""MIS Builder: crea instancias «Balance PYMEs · X» y «Balance Completo · X» por compañía (defecto PYMEs; Meyer Completo), IDEMPOTENTE,
y calcula balance y P&G de RMS y Meyer. APPLY=1 confirma."""
import os, json
APPLY = bool(os.environ.get('APPLY'))
I = env['mis.report.instance'].with_context(active_test=False); R = env['mis.report']
SHORT = {1: 'RMS', 2: 'ET', 3: 'RJB', 4: 'Meyer', 5: 'EC', 6: 'ESAMA', 7: 'ATA', 8: 'Pyme Coaching'}
TPL = {'PYMEs': 'Balance PYMEs (PGCE 2008)', 'Completo': 'Balance completo (PGCE 2008)'}
tpl = {k: R.search([('name','=',v)]) for k, v in TPL.items()}
for c in env['res.company'].search([], order='id'):
    for key in ('PYMEs','Completo'):
        default = 'Completo' if c.id == 4 else 'PYMEs'
        seq = 5000 + c.id*10 + (0 if key == default else 1)
        name = 'Balance %s · %s' % (key, SHORT[c.id])
        if not I.search([('report_id','=',tpl[key].id),('company_id','=',c.id),('multi_company','=',False)]):
            I.create({'name': name, 'report_id': tpl[key].id, 'company_id': c.id, 'multi_company': False, 'sequence': seq, 'widget_show_filters': True,
                'comparison_mode': True, 'target_move': 'posted',
                'period_ids': [(0,0,{'name':'Año actual','mode':'relative','type':'y','offset':0,'duration':1,'sequence':10}),
                               (0,0,{'name':'Año anterior','mode':'relative','type':'y','offset':-1,'duration':1,'sequence':20})]})
            print('  [crear]', name)
def show(inst, top=999, filt=None):
    inst = inst.with_company(inst.company_id)
    mx = inst._compute_matrix()
    print('--', inst.name, '|', [c.label for c in mx.get_column_headers()] if hasattr(mx,'get_column_headers') else '')
    n = 0
    for row in mx.iter_rows():
        vals = [c.val_rendered if c else '' for c in row.iter_cells()]
        if row.kpi.name in filt if filt else True:
            if any(v not in ('', '0.00', 'AccountingNone', None) for v in vals) or row.kpi.type == 'str':
                print('   %-62s %s' % ((row.label or '')[:62], vals[:2]))
                n += 1
                if n >= top: break
for nm in ('Balance PYMEs · RMS','P&G PYMEs · RMS'):
    show(I.search([('name','=',nm)]), top=40)
if APPLY: env.cr.commit(); print('APLICADO')
else: env.cr.rollback(); print('(rollback)')
