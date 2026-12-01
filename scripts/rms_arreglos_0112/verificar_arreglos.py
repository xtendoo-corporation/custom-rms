"""Comprobación (solo lectura salvo ROLLBACK final): facturas de prueba tras aplicar_arreglos.py."""
from odoo import Command
def es(model):
    return env[model].with_context(lang='es_ES')

C = 1
company = es('res.company').browse(C)
env.user.company_id = company
purchase = es('account.journal').search([('company_id', '=', C), ('type', '=', 'purchase'), ('code', '!=', 'DUAIM')], limit=1)
dua = es('account.journal').search([('company_id', '=', C), ('code', '=', 'DUAIM')], limit=1)


def bill(partner, code, journal):
    acc = es('account.account').with_company(company).search([('code', '=', code)], limit=1)
    m = es('account.move').with_company(company).create({
        'move_type': 'in_invoice', 'partner_id': partner.id, 'journal_id': journal.id, 'invoice_date': '2026-11-20',
        'ref': 'TEST', 'invoice_line_ids': [Command.create({'name': 'x', 'account_id': acc.id, 'price_unit': 100})]})
    return m


hotel = es('res.partner').create({'name': 'Hotel prueba', 'supplier_rank': 1})
m = bill(hotel, '629000003', purchase)
print('HOTEL', [(t.name) for t in m.invoice_line_ids.tax_ids], m.amount_total)
ups = es('res.partner').search([('name', 'ilike', 'UPS SCS SPAIN')], limit=1)
m = bill(ups, '624000000', purchase)
print('UPS', m.fiscal_position_id.name, [(t.name) for t in m.invoice_line_ids.tax_ids], m.amount_total)
alt = es('res.partner').create({'name': 'Transitario prueba', 'supplier_rank': 1})
m = bill(alt, '472000000', dua)
print('DUA journal', dua.code, 'sii_enabled factura:', m.sii_enabled)
m2 = bill(alt, '472000000', purchase)
print('mismo en diario compras: sii_enabled', m2.sii_enabled)
env.cr.rollback()
