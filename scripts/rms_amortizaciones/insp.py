import json
env.cr.execute("SET TRANSACTION READ ONLY")
A = env['account.asset'].with_context(active_test=False)
co = env['res.company'].browse(5)
out = {'co': co.name, 'assets': [], 'bal': {}}
for a in A.search([('profile_id', 'in', (74, 75, 76, 77, 79, 78))]):
    L = a.depreciation_line_ids.sorted('line_date')
    out['assets'].append(dict(id=a.id, code=a.code, name=a.name[:50], profile=a.profile_id.id, state=a.state, value=a.purchase_value, pct=a.annual_percentage,
        date=str(a.date_start), n=len(L), posted=len(L.filtered('move_id')), accum=round(sum(L.filtered(lambda l: l.type == 'depreciate' and l.init_entry).mapped('amount')), 2),
        lastline=str(L[-1].line_date) if L else None, lastamt=round(L[-1].amount, 2) if L else None))
Acc = env['account.account'].with_context(active_test=False)
for code in ('28110000', '28160000', '28100000', '28150000', '21100000', '21600000', '21000000'):
    accs = Acc.with_company(co).search([('code', '=', code), ('company_ids', 'in', co.id)])
    for ac in accs:
        env.cr.execute("select count(*), coalesce(sum(balance),0) from account_move_line where account_id=%s and company_id=%s and parent_state='posted'", (ac.id, co.id))
        out['bal'][code] = (ac.id, ac.name if isinstance(ac.name, str) else str(ac.name), env.cr.fetchone())
print('@@JSON@@' + json.dumps(out, default=str) + '@@END@@')
env.cr.rollback()
