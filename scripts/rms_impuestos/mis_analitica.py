import re
I = env['mis.report.instance']
inst = I.search([('name','=','P&G PYMEs · RMS')])
a = env['account.analytic.account'].search([('name','=','FORM-Feria')], limit=1)
for dom in ([], [('analytic_distribution','in',[a.id])]):
    mx = inst.with_context(mis_analytic_domain=dom)._compute_matrix()
    r = [ (row.label[:40], [c.val for c in row.iter_cells()][0]) for row in mx.iter_rows() if re.match(r'^(1\. Importe|4\. Aprov|D\) RESULT)', row.label or '')]
    print('filtro analitica', 'ninguno' if not dom else a.name, r)
env.cr.rollback()
