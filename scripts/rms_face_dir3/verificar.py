"""Verificación FacturaE FACe en LOCAL (odoo shell, siempre ROLLBACK; no envía nada a FACe/AEAT).

    FACE_OUT=/ruta/xml odoo shell -d <bd> < verificar.py

Por cada uno de los 3 clientes: crea una factura de prueba, genera el FacturaE 3.2.2 con el núcleo
(l10n_es_edi_facturae), valida contra el XSD oficial 3.2.2 y comprueba roles DIR3. La firma se hace con un
certificado AUTOFIRMADO de prueba creado dentro de la transacción (el certificado real de RMS se aparta, no se usa).
"""
import base64
import datetime
import os
from lxml import etree

OUT = os.environ.get('FACE_OUT', '/tmp/face_xml')
os.makedirs(OUT, exist_ok=True)
XSD = '/opt/odoo/custom/src/l10n-spain/l10n_es_facturae/data/Facturaev3_2_2.xsd'
ESPERADO = {
    'G97544829': {('A10018358', '01'), ('A10018358', '02'), ('A10018358', '03')},
    'Q5855372H': {('A09018876', '01'), ('A09002976', '02'), ('A09002976', '03')},
    'P4109500A': {('GE0000394', '01'), ('LA0008157', '02'), ('LA0009684', '03')},
}
ok = True


def check(cond, msg):
    global ok
    print(('OK   ' if cond else 'FALLO'), msg)
    ok = ok and bool(cond)


company = env['res.company'].browse(1)
env.user.company_id = company
env = env(context=dict(env.context, lang='es_ES', allowed_company_ids=[1]))

# certificado de prueba autofirmado (real apartado; todo se revierte)
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'PRUEBA LOCAL FACturae'),
                  x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'RMS PRUEBA'), x509.NameAttribute(NameOID.COUNTRY_NAME, 'ES')])
now = datetime.datetime.utcnow()
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30)).sign(key, hashes.SHA256()))
from cryptography.hazmat.primitives.serialization import pkcs12
p12 = pkcs12.serialize_key_and_certificates(b'prueba', key, cert, None, serialization.BestAvailableEncryption(b'x'))
company.sudo().l10n_es_edi_facturae_certificate_ids.write({'active': False})
env['certificate.certificate'].sudo().create({
    'name': 'AUTOFIRMADO PRUEBA', 'content': base64.b64encode(p12), 'pkcs12_password': 'x', 'scope': 'facturae', 'company_id': 1})
env.invalidate_all()
check(company.sudo().l10n_es_edi_facturae_certificate_ids.mapped('name') == ['AUTOFIRMADO PRUEBA'], 'solo cert de prueba activo')

journal = env['account.journal'].search([('company_id', '=', 1), ('type', '=', 'sale')], limit=1)
if 'sii_enabled' in journal._fields:
    journal.sii_enabled = False  # evita cualquier envío SII al validar (se revierte)
tax = env['account.tax'].search([('company_id', '=', 1), ('type_tax_use', '=', 'sale'), ('amount', '=', 21), ('amount_type', '=', 'percent')], limit=1)
bank = env['res.partner.bank'].search([('partner_id', '=', company.partner_id.id), ('sanitized_acc_number', '=', 'ES6521005741430200034941')], limit=1)
check(tax and bank, 'impuesto 21%% venta (%s) y cuenta IBAN RMS (%s)' % (tax.name, bank.acc_number))
schema = etree.XMLSchema(etree.parse(XSD))

for vat, esperado in ESPERADO.items():
    cli = env['res.partner'].with_context(active_test=False).search([('vat', 'in', (vat, 'ES' + vat)), ('parent_id', '=', False)])
    check(len(cli) == 1, '%s: un único cliente raíz (%s)' % (vat, cli.name))
    inv = env['account.move'].create({
        'move_type': 'out_invoice', 'partner_id': cli.id, 'journal_id': journal.id, 'invoice_date': '2026-12-01',
        'partner_bank_id': bank.id, 'ref': 'PRUEBA-FACE',
        'invoice_line_ids': [(0, 0, {'name': 'Servicio de prueba FACe', 'quantity': 2, 'price_unit': 100.0, 'tax_ids': [(6, 0, tax.ids)]})]})
    inv.action_post()
    check(inv.commercial_partner_id == cli, '%s: commercial_partner_id = cliente (contactos con NIF repetido no interfieren)' % vat)
    xml, errors = inv._l10n_es_edi_facturae_render_facturae()
    check(not errors, '%s: render sin errores %s' % (vat, errors))
    fn = os.path.join(OUT, 'facturae_%s.xml' % vat)
    open(fn, 'wb').write(xml if isinstance(xml, bytes) else xml.encode())
    root = etree.fromstring(xml if isinstance(xml, bytes) else xml.encode())
    check(schema.validate(root), '%s: valida contra XSD FacturaE 3.2.2 %s' % (vat, [str(e) for e in schema.error_log][:3]))
    check(root.findtext('.//SchemaVersion') == '3.2.2', '%s: SchemaVersion 3.2.2' % vat)
    got = {(c.findtext('CentreCode'), c.findtext('RoleTypeCode'))
           for c in root.findall('.//BuyerParty//AdministrativeCentre')}
    check(got == esperado, '%s: centros del comprador %s' % (vat, sorted(got)))
    check(root.find('.//{http://www.w3.org/2000/09/xmldsig#}Signature') is not None, '%s: lleva ds:Signature (autofirmada de prueba)' % vat)
    check(root.findtext('.//SellerParty//TaxIdentificationNumber') == 'ESB41806001', '%s: emisor ESB41806001' % vat)
    print('     total %s | XML: %s' % (root.findtext('.//InvoiceTotal'), fn))

print('RESULTADO:', 'TODO OK' if ok else 'HAY FALLOS')
env.cr.rollback()
