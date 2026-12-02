import re
M = env['ir.ui.menu'].with_context(lang='es_ES')
pats = ['303','111','115','349','390','Intrastat','SII','Sumas','Mayor','Diario','MIS','Informes MIS','Balance','Activos','Amortiz','Comision','Comisiones','Liquidaci','Margen','Valoraci','Vencimientos','Agentes','Gastos','Asistencias','Ausencias','Flota','Festivos','IVA']
seen=set()
for m in M.search([('active','=',True)]):
    n = m.display_name or ''
    if any(p.lower() in (m.name or '').lower() for p in pats) and n not in seen and m.action or m.child_id and False:
        seen.add(n); print(n)
