I = env['mis.report.instance']
for i in I.search([]): print('inst', i.id, i.name[:70], i.company_id.id, i.sequence, i.report_id.name)
for r in env['mis.report'].search([]): print('rep', r.id, r.name[:60], r.kpi_ids and len(r.kpi_ids))
print('analytic filter field', [f for f in I._fields if 'analytic' in f])
print(env['account.analytic.account'].search([], limit=8).mapped('name'))
