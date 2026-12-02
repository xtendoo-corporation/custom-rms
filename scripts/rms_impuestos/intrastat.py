"""Intrastat (11): crea los codigos HS que salen de las facturas, asigna producto a las lineas UE (Luminex compra / venta DE) y genera
declaraciones de llegadas y expediciones 11/2026 de RMS. IDEMPOTENTE. Lo que falte (peso, ...) se deja vacio y se lista."""
E = env
for _p in E['res.partner'].search([('vat','=','DE811234567')]): _p.with_context(no_vat_validation=True).vat = 'DE129274202'
hs = E['hs.code']
def code(local, name):
    c = hs.search([('local_code','=',local)], limit=1)
    return c or hs.create({'local_code': local, 'description': name})
c_giga = code('85176200', 'Aparatos para la recepción, conversión y emisión de voz, imagen u otros datos (switches)')
bel = E['res.country'].search([('code','=','BE')], limit=1)
pr = E['product.product'].search([('default_code','=','LU 01 00106-1G-POE')], limit=1)
if not pr:
    pr = E['product.product'].create({'name':'GigaCore S30-I-24R1-6S1-POE (Luminex)','default_code':'LU 01 00106-1G-POE','type':'consu','is_storable':False,
        'hs_code_id':c_giga.id,'origin_country_id':bel.id,'purchase_ok':True,'sale_ok':True})
for k in ('ENSAYO-IMP-10','ENSAYO-IMP-V1'):
    m = E['account.move'].search([('invoice_origin','=',k),('company_id','=',1)])
    l = m.invoice_line_ids[0]
    PRICE = {'ENSAYO-IMP-10': (8, 1150.0), 'ENSAYO-IMP-V1': (2, 1500.0)}[k]
    if l.product_id != pr or l.price_unit != PRICE[1]:
        keep = {'account_id': l.account_id.id, 'tax_ids': [(6,0,l.tax_ids.ids)], 'name': l.name, 'quantity': PRICE[0], 'price_unit': PRICE[1]}
        m.button_draft(); l.write(dict(keep, product_id=pr.id)); l.write(keep); m.action_post(); print(k,'producto asignado', m.name, m.amount_untaxed)
# Dato que Odoo exige y no sale de la factura: peso del producto (aqui 1 kg DE PRUEBA, la ficha real de Luminex no lo trae) y pais origen/destino en la factura
if not pr.weight: pr.weight = 1.0; print('peso de prueba 1 kg en', pr.default_code)
for k in ('ENSAYO-IMP-10','ENSAYO-IMP-V1'):
    m = E['account.move'].search([('invoice_origin','=',k),('company_id','=',1)])
    if not m.src_dest_country_id: m.src_dest_country_id = m.partner_id.country_id; print('pais origen/destino', m.name, m.src_dest_country_id.code)
D = E['intrastat.product.declaration']
for typ in ('arrivals','dispatches'):
    d = D.search([('company_id','=',1),('year','=','2026'),('month','=','11'),('declaration_type','=',typ)], limit=1)
    if not d: d = D.create({'company_id':1,'year':'2026','month':'11','declaration_type':typ})
    d.action_gather() if d.state=='draft' else None
    print('=== Intrastat', typ, d.display_name if hasattr(d,'display_name') else d.id, d.state, 'lineas', len(d.computation_line_ids) if 'computation_line_ids' in d._fields else '-')
    for l in (d.computation_line_ids if 'computation_line_ids' in d._fields else []):
        print('   comp:', l.invoice_id.name if 'invoice_id' in l._fields else '', l.product_id.display_name[:30], 'hs', l.hs_code_id.local_code, 'orig', l.src_dest_country_id.code if 'src_dest_country_id' in l._fields else '', 'peso', l.weight, 'importe', l.amount_company_currency, 'trans', l.transaction_id.code)
    try:
        d.generate_declaration(); print('   declaracion generada; lineas', len(d.declaration_line_ids), [ (x.hs_code_id.local_code, x.amount_company_currency, x.weight, x.src_dest_country_code) for x in d.declaration_line_ids])
    except Exception as e: print('   generate_declaration FALLO:', str(e)[:300])
    try:
        if not d.xml_attachment_id: d.generate_xml()
        import base64; print('   fichero', d.xml_attachment_id.name, '\n' + base64.b64decode(d.xml_attachment_id.datas).decode()[:400])
    except Exception as e: print('   xml/export FALLO:', str(e)[:300])
E.cr.commit()
