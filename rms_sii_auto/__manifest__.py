{
    "name": "RMS SII: envío automático y estado visible",
    "summary": "Estado SII visible en facturas y listados, filtros de no enviadas y "
    "programación automática de las facturas pendientes (ventas, compras y DUA)",
    "version": "19.0.1.0.0",
    "category": "Accounting/Localizations",
    "author": "Custom RMS",
    "license": "LGPL-3",
    "depends": ["l10n_es_aeat_sii_oca"],
    "data": [
        "data/ir_cron.xml",
        "views/account_move_views.xml",
    ],
    "installable": True,
}
