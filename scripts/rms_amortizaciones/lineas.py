import json
A = env['account.asset'].with_context(active_test=False)
out = {}
for aid in (32, 33, 88):
    a = A.browse(aid)
    out[aid] = [(str(l.line_date), l.type, round(l.amount, 2), bool(l.init_entry), bool(l.move_id), round(l.remaining_value, 2)) for l in a.depreciation_line_ids.sorted('line_date')]
    out[aid].append(('lock', str(a.company_id.fiscalyear_lock_date), a.date_start.isoformat(), a.annual_percentage, a.prorata, a.method_time))
print('@@JSON@@' + json.dumps(out, default=str) + '@@END@@')
