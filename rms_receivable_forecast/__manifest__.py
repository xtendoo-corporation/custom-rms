{
    "name": "Previsión de cobros",
    "summary": "Partidas abiertas de clientes en un único informe: facturas "
    "pendientes, anticipos sin factura y compensaciones en cuenta puente",
    "version": "19.0.1.0.0",
    "category": "Accounting",
    "author": "Xtendoo",
    "website": "https://xtendoo.es",
    "license": "LGPL-3",
    "depends": ["account"],
    "data": [
        "security/ir.model.access.csv",
        "security/security.xml",
        "views/account_account_views.xml",
        "views/receivable_forecast_views.xml",
    ],
    "installable": True,
}
