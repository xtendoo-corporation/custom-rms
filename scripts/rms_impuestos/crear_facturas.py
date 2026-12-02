"""IDEMPOTENTE. Registra por ORM en la copia las 12 facturas modelo de ~/Documentos/rms/05-operativa-compras
(+ 2 ventas UE/exportación). Marca cada una con ref/ENSAYO-IMP-xx; si ya existe no la duplica. Los DUA 13-16
ya estan en la copia (FC/26/000001 id 620 y FC/26/000002 id 621). Solo local."""
import os
from datetime import date
from odoo import fields
E = env
def tax(name, use, comp):
    t = E['account.tax'].search([('name','=',name),('type_tax_use','=',use),('company_id','=',comp)], limit=1)
    assert t, (name, use, comp); return t
def partner(name, vat=None, country=None, find=None, supplier=True):
    p = E['res.partner'].search([('id','=',find)]) if find else E['res.partner']
    if not p:
        p = E['res.partner'].search([('name','=',name)], limit=1)
    if not p:
        p = E['res.partner'].with_context(no_vat_validation=True).create({'name': name, 'vat': vat, 'country_id': E['res.country'].search([('code','=',country)]).id if country else False,
                                      'supplier_rank': 1 if supplier else 0, 'customer_rank': 0 if supplier else 1})
        print('  partner creado', name)
    return p
def prod(code, comp=1):
    return E['product.product'].with_company(comp).search([('default_code','=',code)], limit=1)
def jrn(code_or_type, comp):
    dom = [('company_id','=',comp)] + ([('code','=',code_or_type)] if len(code_or_type) <= 5 else [('type','=',code_or_type)])
    return E['account.journal'].search(dom, limit=1)
def fp(name, comp=1):
    return E['account.fiscal.position'].search([('name','=',name),('company_id','=',comp)], limit=1)
def acc(code, comp=1):
    return E['account.account'].with_company(comp).search([('code','=',code),('company_ids','in',comp)], limit=1)

def mk(key, mt, comp, jcode, part, d, lines, cur='EUR', fpos=None, ref=None):
    M = E['account.move'].with_company(comp)
    old = M.search([('invoice_origin','=',key),('company_id','=',comp)])
    if old:
        print(key, 'ya existe', old[0].name, old[0].state); return old[0]
    vals = {'move_type': mt, 'company_id': comp, 'journal_id': jrn(jcode, comp).id, 'partner_id': part.id,
            'invoice_date': d, 'date': d, 'ref': ref or key, 'invoice_origin': key, 'currency_id': E['res.currency'].search([('name','=',cur)]).id,
            'fiscal_position_id': fpos.id if fpos else False, 'invoice_line_ids': [(0,0,l) for l in lines]}
    if mt.startswith('out'): vals.pop('ref')
    m = M.create(vals)
    m.action_post()
    print(key, m.name, mt, m.currency_id.name, 'base', m.amount_untaxed, 'total', m.amount_total, '|', [(l.account_id.code, round(l.balance,2)) for l in m.line_ids][:6])
    return m

ES, NS = 'ES', None
R = 1
# 01 3KW Flightcase - mercancia 21 % (pedido 4385)
p01 = partner('3KW FLIGHTCASE, S.L.', 'ESB91770784', 'ES')
mk('ENSAYO-IMP-01', 'in_invoice', R, 'FACTU', p01, date(2026,11,6), [{'name':'FC4LEOPARD Flight case para 4 Leopard','quantity':11,'price_unit':656.0,'account_id':acc('600001000').id,'tax_ids':[(6,0,tax('21% G','purchase',R).ids)]}], ref='G26/0217')
# 02 Acustica Ilustrada - servicios RF 21 % (cuenta 623)
mk('ENSAYO-IMP-02', 'in_invoice', R, 'FACTU', partner(None, find=27575), date(2026,11,28), [
    {'name':'Servicios de consultoría de RF Noviembre','quantity':1,'price_unit':1300.0,'product_id':prod('GTO-PROF').id,'tax_ids':[(6,0,tax('21% S','purchase',R).ids)]},
    {'name':'Kilometro visita USE Sonido','quantity':408,'price_unit':0.26,'product_id':prod('GTO-PROF').id,'tax_ids':[(6,0,tax('21% S','purchase',R).ids)]}], ref='2600000044')
# 03 Hotel Abades - alojamiento 10 % (gasto comercial empleado Coll)
mk('ENSAYO-IMP-03', 'in_invoice', R, 'FACTU', partner(None, find=28848), date(2026,11,19), [{'name':'Alojamiento 16-19/11 Mateo Coll','quantity':1,'price_unit':162.0,'product_id':prod('GTO-HOTEL').id}], ref='3AAF/468918')
# 04 Altius transporte Alemania-Madrid 21 %
mk('ENSAYO-IMP-04', 'in_invoice', R, 'FACTU', partner(None, find=22988), date(2026,8,18), [{'name':'TRANSPORTE ALEMANIA-MADRID PO_4280','quantity':1,'price_unit':350.87,'product_id':prod('GTO-TRP').id}], ref='MDP26-6381')
# 05 UPS - cargos no sujetos a IVA (art. 78 LIVA)
mk('ENSAYO-IMP-05', 'in_invoice', R, 'FACTU', partner(None, find=28860), date(2026,11,30), [{'name':'UPS cargos no sujetos a IVA','quantity':1,'price_unit':4368.72,'account_id':acc('600000200').id,'tax_ids':[(6,0,tax('0% S EXEMPT NS','purchase',R).ids)]}], ref='202610571890')
# 06 Juan Guerrero - servicio profesional 21 % + IRPF 15 % (30/09 = 3T)
mk('ENSAYO-IMP-06', 'in_invoice', R, 'FACTU', partner(None, find=22805), date(2026,9,30), [{'name':'Servicio Sonido RMS 137 h','quantity':137,'price_unit':15.0,'product_id':prod('GTO-PROF').id,'tax_ids':[(6,0,(tax('21% S','purchase',R)|tax('15% WHI','purchase',R)).ids)]}], ref='JGM-2026-0063')
# 07 Alquiler nave 77 Vallecas - 21 % + retencion 19 %
mk('ENSAYO-IMP-07', 'in_invoice', R, 'FACTU', partner(None, find=28899), date(2026,11,1), [{'name':'Alquiler nave 77 de Vallecas Noviembre 2026','quantity':1,'price_unit':1214.11,'account_id':acc('621000016').id,'tax_ids':[(6,0,(tax('21% S','purchase',R)|tax('19% WH lease','purchase',R)).ids)]}], ref='423')
# 08 Gesternova (ET, compania 2) - electricidad 21 %
E2 = 2
mk('ENSAYO-IMP-08', 'in_invoice', E2, 'FACTU', partner(None, find=28083), date(2026,11,12), [{'name':'Suministro eléctrico 01-21/10/2026','quantity':1,'price_unit':528.21,'product_id':prod('GTO-ELEC', E2).id,'tax_ids':[(6,0,tax('21% S','purchase',E2).ids)]}], ref='GESTVS_6845135')
# 09 Amazon (vendedor chino con NIF ES, ISP art.194): 21 % ISP -> [12]/[13]
p09 = partner('SHENZHENSHIBOYEKEJIYOUXIANGONGSI', 'ESN0295040J', 'CN')
f51 = fp('National Reverse charge')
mk('ENSAYO-IMP-09', 'in_invoice', R, 'FACTU', p09, date(2026,7,20), [{'name':'Acer Hub USB C 5 en 1','quantity':1,'price_unit':11.93,'product_id':prod('GTO-INFO').id}], fpos=f51, ref='ES600A72MBARPI')
# 10 Luminex (UE, bienes 0 % -> adquisicion intracomunitaria 21 %) -> [10]/[11] y 349 clave A
fEU = fp('Intra-community')
mk('ENSAYO-IMP-10', 'in_invoice', R, 'FACTU', partner(None, find=22754), date(2026,11,23), [{'name':'GigaCore S30-I-24R1-6S1-POE','quantity':8,'price_unit':1150.0,'account_id':acc('600001000').id,'tax_ids':[(6,0,tax('21% EU G','purchase',R).ids)]}], fpos=fEU, ref='INV/2026/03191')
# 11 DiGiCo UK (GBP 34.742,59, mercancia fuera UE: el IVA va por DUA) y 12 Meyer Sound Inc. (USD 44.418,24)
fEX = fp('Extra-community')
p12 = partner(None, find=23394)
mk('ENSAYO-IMP-11', 'in_invoice', R, 'FACTU', partner(None, find=23409), date(2026,11,23), [{'name':'DiGiCo Q225 consolas, racks y modulos (Ex Works)','quantity':1,'price_unit':34742.59,'account_id':acc('600001000').id,'tax_ids':[(6,0,tax('Exempt DUA','purchase',R).ids)]}], cur='GBP', fpos=fEX, ref='62398')
mk('ENSAYO-IMP-12', 'in_invoice', R, 'FACTU', p12, date(2026,11,20), [{'name':'Meyer Sound UP-4slim / ULTRA-X20 (kits, deduccion 1470)','quantity':1,'price_unit':44418.24,'account_id':acc('600001000').id,'tax_ids':[(6,0,tax('Exempt DUA','purchase',R).ids)]}], cur='USD', fpos=fEX, ref='181419')
# Ventas: entrega intracomunitaria (349 clave E) y exportacion
cEU = partner('ENSAYO Cliente Alemania GmbH', 'DE129274202', 'DE', supplier=False)
cEX = partner('ENSAYO Cliente Marruecos SARL', 'MA1234567', 'MA', supplier=False)
mk('ENSAYO-IMP-V1', 'out_invoice', R, 'A', cEU, date(2026,11,26), [{'name':'Venta equipos audio UE (exenta art. 25)','quantity':2,'price_unit':1500.0,'account_id':acc('700001000').id,'tax_ids':[(6,0,tax('0% EU G','sale',R).ids)]}], fpos=fEU)
mk('ENSAYO-IMP-V2', 'out_invoice', R, 'A', cEX, date(2026,11,28), [{'name':'Exportación equipos audio (exenta art. 21)','quantity':1,'price_unit':4200.0,'account_id':acc('700001000').id,'tax_ids':[(6,0,tax('0% EX G','sale',R).ids)]}], fpos=fEX)
for k in ('ENSAYO-IMP-11','ENSAYO-IMP-12'):
    m = E['account.move'].search([('invoice_origin','=',k),('company_id','=',R)])
    if m and any(t.name == '0% G' for t in m.invoice_line_ids.tax_ids):
        m.button_draft(); m.invoice_line_ids.write({'tax_ids': [(6,0,tax('Exempt DUA','purchase',R).ids)]}); m.action_post(); print(k,'corregido a Exempt DUA')
E.cr.commit() if os.environ.get('COMMIT','1')=='1' else E.cr.rollback()
