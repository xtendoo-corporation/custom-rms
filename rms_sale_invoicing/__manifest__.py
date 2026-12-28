{
    "name": "RMS · Facturar lo entregado",
    "summary": "Los productos almacenables se facturan por la cantidad entregada",
    "version": "19.0.1.0.0",
    "category": "Sales/Sales",
    "author": "Xtendoo",
    "website": "https://xtendoo.es",
    "license": "LGPL-3",
    "depends": ["sale_stock"],
    "data": [
        "views/res_config_settings_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
