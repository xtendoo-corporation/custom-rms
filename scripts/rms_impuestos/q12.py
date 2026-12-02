Pf = env['account.asset.profile']
print('metodos:', Pf._fields['method'].selection, '| tiempo:', Pf._fields['method_time'].selection, '| periodo:', Pf._fields['method_period'].selection)
ps = Pf.search([('company_id','=',1)])
print('perfiles cia1', len(ps))
from collections import Counter
print(Counter((p.method, p.method_time, p.method_number, p.method_period, p.prorata) for p in ps).most_common(10))
for p in ps[:6]: print(' ', p.id, p.name[:40], p.method, p.method_time, p.method_number, p.method_period, p.method_progress_factor, '| cuentas', p.account_asset_id.code, p.account_depreciation_id.code, p.account_expense_depreciation_id.code, p.journal_id.code)
print('activos cia1', env['account.asset'].search_count([('company_id','=',1)]), Counter(env['account.asset'].search([('company_id','=',1)]).mapped('state')))
print('perfiles sin metodo_number:', len([p for p in ps if not p.method_number]))
