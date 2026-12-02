"""SII: genera el diccionario/XML de recibidas y emitidas de las facturas ENSAYO-IMP + DUA SIN ENVIAR. Solo lectura."""
import json
M = env['account.move']
ms = M.search([('invoice_origin','like','ENSAYO-IMP%'),('state','=','posted')], order='id') | M.browse([620,621])
print('jobs SII en cola:', env['queue.job'].search_count([('state','in',('pending','enqueued','started')),('name','ilike','sii')]) if 'queue.job' in env else 'sin queue')
for m in ms.sorted('id'):
    co = m.company_id
    out = {'cia': co.id, 'sii_enabled': co.sii_enabled, 'jrn_sii': m.journal_id.sii_enabled if 'sii_enabled' in m.journal_id._fields else None}
    try:
        d = m.with_company(co)._get_aeat_invoice_dict()
        node = d.get('FacturaExpedida') or d.get('FacturaRecibida') or {}
        out.update({'tipo': node.get('TipoFactura'), 'desc': (node.get('DescripcionOperacion') or '')[:40],
            'clave': node.get('ClaveRegimenEspecialOTrascendencia'), 'ctp': list((node.get('Contraparte') or node.get('Contraparte') or {}).keys())[:3],
            'periodo': d.get('PeriodoLiquidacion') or d.get('PeriodoImpositivo'), 'FechaRegContable': node.get('FechaRegContable')})
        for k in ('TipoDesglose','DesgloseFactura','DesgloseIVA'):
            if k in node: out['desglose'] = json.dumps(node[k], default=str)[:260]
    except Exception as e: out['ERR'] = str(e)[:200]
    print(m.id, m.name, m.move_type, m.partner_id.name[:22], '|', m.aeat_state if 'aeat_state' in m._fields else '', out)
