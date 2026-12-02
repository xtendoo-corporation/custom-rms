"""Amortizaciones (20): una ficha de cada metodo (perfil de ensayo sobre cuentas Maquinaria 213/2813/681) con cuadro y asiento. IDEMPOTENTE por nombre. El % real por perfil lo da Jorge."""
import datetime
E = env
Pf = E['account.asset.profile']; A = E['account.asset']
sel = Pf._fields['method'].get_description(E)['selection']; print('metodos:', sel)
print('campos perfil:', [f for f in Pf._fields if f in ('annual_percentage','method_time','method_number','method_period','method_end','prorata','days_calc','method_progress_factor','open_asset','group_ids')])
base = Pf.search([('account_asset_id.code','=','213000009')], limit=1)
print('perfil base', base.name, 'sec?', base.journal_id.code)
for code, label in sel:
    nm = 'ENSAYO Amortizacion %s' % code
    p = Pf.search([('name','=',nm)], limit=1)
    if not p:
        vals = {'name': nm, 'company_id': 1, 'journal_id': base.journal_id.id, 'account_asset_id': base.account_asset_id.id, 'account_depreciation_id': base.account_depreciation_id.id,
                'account_expense_depreciation_id': base.account_expense_depreciation_id.id, 'method': code, 'method_time': 'year', 'method_number': 5, 'method_period': 'month', 'prorata': True}
        if 'annual_percentage' in Pf._fields: vals.update({'method_time': 'percentage', 'annual_percentage': 20.0})
        if code in ('degr-linear','degr-limit','degressive'): vals.update({'method_progress_factor': 0.3, 'method_time': 'year', 'method_number': 5, 'method_period': 'year'})
        p = Pf.create(vals)
    an = 'ENSAYO Activo %s' % code
    a = A.search([('name','=',an)], limit=1)
    if not a:
        a = A.create({'name': an, 'profile_id': p.id, 'purchase_value': 12000.0, 'date_start': datetime.date(2026,11,1), 'company_id': 1})
        a.compute_depreciation_board()
    if a.state == 'draft': a.validate()
    ln = a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate')
    print('== %s  metodo=%s  valor=%s  lineas=%s  fin=%s' % (a.name, a.method if 'method' in a._fields else '', a.purchase_value, len(ln), ln[-1:].line_date))
    print('   cuadro (5 primeras):', [(str(l.line_date), round(l.amount,2), round(l.remaining_value,2)) for l in ln[:5]])
    first = ln.filtered(lambda l: l.line_date <= datetime.date(2026,12,31))[:2]
    for l in first:
        if not l.move_id: l.create_move()
    for l in first:
        if l.move_id: print('   asiento', l.move_id.name or '(borrador)', l.move_id.state, [(x.account_id.code, round(x.debit,2), round(x.credit,2)) for x in l.move_id.line_ids])
E.cr.commit()
