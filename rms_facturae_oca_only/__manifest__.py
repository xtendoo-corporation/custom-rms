{
    'name': 'RMS Facturae: solo OCA (oculta el Facturae del núcleo)',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Localizations/EDI',
    'summary': "Deja un único flujo Facturae/FACe (OCA l10n_es_facturae + _face) y "
               "oculta la casilla «Factura-e» de Enviar e imprimir del núcleo de Odoo",
    'author': 'Xtendoo',
    'website': 'https://xtendoo.es',
    'depends': [
        'l10n_es_edi_facturae',
        'l10n_es_facturae',
        'l10n_es_facturae_face',
    ],
    'data': [],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
