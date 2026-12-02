import re
I = env['mis.report.instance']
inst = I.search([('name','=','Balance PYMEs · RMS')])
mx = inst._compute_matrix()
for row in mx.iter_rows():
    if re.match(r'^(TOTAL|[A-C]\) )', row.label or ''):
        print('  %-70s %s' % (row.label[:70], [c.val for c in row.iter_cells()][:2]))
# mayor: activo - (pasivo+PN) en grupos 1-5 (+resultado 6/7) debe ser 0
g = env['account.move.line']._read_group([('company_id','=',1),('parent_state','=','posted')], [], ['balance:sum'])
print('suma de TODOS los apuntes cia 1 (debe ser 0):', round(g[0][0],2))
