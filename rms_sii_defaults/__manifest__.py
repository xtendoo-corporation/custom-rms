{
    "name": "RMS SII: descripción y fecha de registro por defecto",
    "summary": "DescripcionOperacion automática (S/FRA nº proveedor, en el DUA con el proveedor original por MRN) y FechaRegContable de los DUA",
    "version": "19.0.1.2.0",
    "category": "Accounting/Localizations",
    "author": "Custom RMS",
    "license": "LGPL-3",
    "depends": ["l10n_es_aeat_sii_oca"],
    "data": ["views/account_move_views.xml"],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
