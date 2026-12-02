import json
env.cr.execute("SET TRANSACTION READ ONLY")
P = env['account.asset.profile'].with_context(active_test=False)
A = env['account.asset'].with_context(active_test=False)
def code(acc, co):
    return acc.with_company(co).code if acc else False
res = {'profiles': [], 'assets': []}
for p in P.search([]):
    co = p.company_id
    res['profiles'].append(dict(id=p.id, name=p.name, company=co.id, active=p.active,
        asset=code(p.account_asset_id, co), dep=code(p.account_depreciation_id, co), exp=code(p.account_expense_depreciation_id, co),
        method=p.method, time=p.method_time, number=p.method_number, period=p.method_period, pct=p.annual_percentage,
        nassets=A.search_count([('profile_id','=',p.id)])))
for a in A.search([]):
    L = a.depreciation_line_ids
    res['assets'].append(dict(id=a.id, name=a.name, code=a.code, company=a.company_id.id, state=a.state, profile=a.profile_id.id,
        value=a.purchase_value, date=str(a.date_start), number=a.method_number, period=a.method_period, time=a.method_time,
        pct=a.annual_percentage, prorata=a.prorata,
        lines=len(L), posted=len(L.filtered(lambda l: l.move_id)), init=len(L.filtered(lambda l: l.type=='depreciate' and l.init_entry)),
        removal=len(L.filtered(lambda l: l.type=='remove')),
        last=str(max(L.mapped('line_date'))) if L else None,
        sumdep=sum(L.filtered(lambda l: l.type=='depreciate').mapped('amount'))))
print('@@JSON@@' + json.dumps(res, default=str) + '@@END@@')
env.cr.rollback()
