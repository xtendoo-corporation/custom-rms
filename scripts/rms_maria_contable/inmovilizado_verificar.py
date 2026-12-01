# Verifica #21 con prueba real (rollback): factura de compra con perfil 2 -> ficha -> amortización contabilizada.
import datetime
res = []
def chk(n, c): res.append(bool(c)); print(('OK  ' if c else 'FALLA ') + n)
P = env['account.asset.profile'].sudo(); AC = env['account.account'].sudo()
def code(p, f): return p.with_company(p.company_id)[f].code
chk('perfil 2: 280600000 / 680000000', code(P.browse(2), 'account_depreciation_id') == '280600000' and code(P.browse(2), 'account_expense_depreciation_id') == '680000000')
chk('perfil 60 gasto 681000000', code(P.browse(60), 'account_expense_depreciation_id') == '681000000')
chk('perfil 78 dep 28150000', code(P.browse(78), 'account_depreciation_id') == '28150000')
bad = [p.id for p in P.search([]) if p.account_asset_id == p.account_depreciation_id or code(p, 'account_expense_depreciation_id')[:2] != '68' and p.id != 65 and p.id != 66 and p.company_id.id != 5]
chk('ningún perfil con dep == activo ni gasto fuera de 68x (RMS/ET/RJB): %s' % bad, not bad)

co = env['res.company'].browse(1)
env = env(context=dict(env.context, allowed_company_ids=[1]))
prof = P.browse(2)
partner = env['res.partner'].sudo().search([('supplier_rank', '>', 0)], limit=1)
j = env['account.journal'].sudo().search([('type', '=', 'purchase'), ('company_id', '=', 1)], limit=1)
inv = env['account.move'].sudo().with_company(co).create({
    'move_type': 'in_invoice', 'partner_id': partner.id, 'journal_id': j.id,
    'invoice_date': datetime.date(2026, 12, 1), 'date': datetime.date(2026, 12, 1), 'ref': 'PRUEBA-INMOV-1',
    'invoice_line_ids': [(0, 0, {'name': 'Licencia software (prueba)', 'quantity': 1, 'price_unit': 1200.0,
                                 'account_id': prof.account_asset_id.id, 'asset_profile_id': prof.id,
                                 'tax_ids': [(6, 0, [])]})]})
inv.action_post()
asset = env['account.asset'].sudo().search([('profile_id', '=', 2), ('account_move_line_ids.move_id', '=', inv.id)]) or env['account.asset'].sudo().search([('profile_id', '=', 2)], order='id desc', limit=1)
chk('factura contabilizada y ficha generada', inv.state == 'posted' and asset and asset.id != 3)
print('   ficha', asset.name, asset.purchase_value, 'cuotas', len(asset.depreciation_line_ids), 'perfil', asset.profile_id.id)
chk('valor de compra 1200', abs(asset.purchase_value - 1200) < 0.01)
asset.compute_depreciation_board()
lines = asset.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate')
chk('cuadro de amortización suma 1200', abs(sum(lines.mapped('amount')) - 1200) < 0.01)
l0 = lines.sorted('line_date')[0]
l0.create_move()
mv = l0.move_id
cods = {}
for ml in mv.line_ids: cods[ml.account_id.with_company(co).code] = round(ml.debit - ml.credit, 2)
print('   asiento amortización', mv.name, cods)
chk('asiento: gasto 680000000 al debe y 280600000 al haber', cods.get('680000000', 0) > 0 and cods.get('280600000', 0) < 0 and '206000002' not in cods)
env.cr.rollback()
print('RESULTADO:', 'TODO OK (%d/%d)' % (sum(res), len(res)) if all(res) else 'HAY FALLOS')
