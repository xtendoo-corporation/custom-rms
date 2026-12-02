import json
env.cr.execute("SET TRANSACTION READ ONLY")
A = env['account.asset'].with_context(active_test=False)
co = env['res.company'].browse(1)
res = {}
for a in A.search([('company_id', '=', 1)]):
    L = a.depreciation_line_ids
    init = sum(L.filtered(lambda l: l.type == 'depreciate' and l.init_entry).mapped('amount'))
    dep = a.profile_id.account_depreciation_id.with_company(co).code
    r = res.setdefault(dep, [0, 0, 0]); r[0] += init; r[1] += 1; r[2] += a.purchase_value
env.cr.execute("""select a.code_store->>'1', count(l.id), coalesce(sum(l.balance),0) from account_account a join account_move_line l on l.account_id=a.id and l.parent_state='posted' and l.company_id=1
 where a.code_store->>'1' like '281%' group by 1 order by 1""")
bal = env.cr.fetchall()
env.cr.execute("""select m.name, m.date, m.state, count(l.id) from account_move m join account_move_line l on l.move_id=m.id join account_account a on a.id=l.account_id
 where m.company_id=1 and (a.code_store->>'1' like '281%' or a.code_store->>'1' like '217%') group by 1,2,3 order by 2""")
mv = env.cr.fetchall()
print('@@JSON@@' + json.dumps({'init': {k: [round(x, 2) for x in v] for k, v in res.items()}, 'bal': bal, 'moves': mv}, default=str) + '@@END@@')
env.cr.rollback()
