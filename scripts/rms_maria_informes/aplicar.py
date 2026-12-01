"""#27 P&G por analítica: crea (idempotente) la instancia MIS «Pérdidas y ganancias PYMEs (filtrable por analítica)».
   Simulación por defecto; APPLY=1 aplica.
    docker exec -i -e APPLY=1 odoo_19-odoo-1 odoo shell -d <bd> --no-http < aplicar.py
No crea módulos ni toca permisos: usa MIS Builder + plantillas PGCE de l10n_es_mis_report, que ya están instalados.
(#28 Mayor por analítica no necesita nada: el asistente estándar «Libro mayor» de account_financial_report trae
 el filtro «Centros de coste» = cuentas analíticas.)
"""
import os

APPLY = bool(os.environ.get('APPLY'))
Report = env['mis.report']
Instance = env['mis.report.instance']
cambios = 0

DEFS = [
    ('Pérdidas y ganancias PYMEs (PGCE 2008)', 'Pérdidas y ganancias PYMEs · filtrable por analítica'),
]
for tpl_name, inst_name in DEFS:
    tpl = Report.search([('name', '=', tpl_name)], limit=1)
    if not tpl:
        print('[aviso] no existe la plantilla', tpl_name)
        continue
    inst = Instance.search([('name', '=', inst_name), ('report_id', '=', tpl.id)], limit=1)
    if inst:
        print('[conservada]', inst_name)
        continue
    cambios += 1
    print('[crear]', inst_name)
    if APPLY:
        Instance.create({
            'name': inst_name, 'report_id': tpl.id, 'multi_company': True, 'widget_show_filters': True,
            'comparison_mode': True, 'target_move': 'posted',
            'period_ids': [
                (0, 0, {'name': 'Año actual', 'mode': 'relative', 'type': 'y', 'offset': 0, 'duration': 1, 'sequence': 10}),
                (0, 0, {'name': 'Año anterior', 'mode': 'relative', 'type': 'y', 'offset': -1, 'duration': 1, 'sequence': 20}),
            ],
        })
if APPLY:
    env.cr.commit()
print('RESUMEN (%s): %d cambios' % ('APLICADO' if APPLY else 'SIMULACION', cambios))
