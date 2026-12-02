u = env['res.users'].browse(35)
I = env['mis.report.instance'].with_user(u).with_company(1)
for nm in ('Balance PYMEs · RMS','Balance Completo · RMS','P&G PYMEs · RMS'):
    i = I.search([('name','=',nm)])
    print(nm, 'visible para María:', bool(i), end=' | ')
    try:
        a = i.print_pdf(); b = i.export_xls(); print('PDF', a.get('report_name') or a.get('type'), 'XLSX', b.get('report_name') or b.get('type'))
    except Exception as e: print('FALLO', str(e)[:200])
print('instancias visibles para María en cia 1:', I.search([('company_id','=',1)]).mapped('name'))
