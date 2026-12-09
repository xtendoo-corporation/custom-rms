"""Copia los DIR3 de los contactos «FACe Center» (núcleo) a los campos del módulo OCA
l10n_es_facturae en la ficha del cliente. IDEMPOTENTE.

Rol 01 -> oficina_contable · 02 -> organo_gestor · 03 -> unidad_tramitadora · 04 -> organo_proponente
Marca facturae=True y fuerza facturae_version=3_2_2 (el defecto del módulo es 3.2). NO toca l10n_es_facturae_sending_code
(el envío automático a FACe se activa cliente a cliente, a mano, tras probar en FACe).

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK):
    APPLY=1 odoo shell -d <bd> < dir3_a_campos_oca.py    # aplica (solo con OK de Dani)
    odoo shell -d <bd> < dir3_a_campos_oca.py            # simulación
"""
import os

APPLY = bool(os.environ.get('APPLY'))
ROLES = {'01': 'oficina_contable', '02': 'organo_gestor', '03': 'unidad_tramitadora', '04': 'organo_proponente'}

centers = env['res.partner'].with_context(active_test=False).search([('type', '=', 'facturae_ac')])
for cli in centers.mapped('parent_id'):
    vals = {}
    for ac in cli.child_ids.filtered(lambda c: c.type == 'facturae_ac'):
        for role in ac.l10n_es_edi_facturae_ac_role_type_ids:
            if role.code in ROLES:
                vals[ROLES[role.code]] = ac.l10n_es_edi_facturae_ac_center_code
    if not cli.facturae:
        vals['facturae'] = True
    vals['facturae_version'] = '3_2_2'  # el valor por defecto del módulo es 3_2; Sage emitía 3.2.2
    changes = {k: v for k, v in vals.items() if cli[k] != v}
    print('%s (%s): %s' % (cli.name, cli.vat, changes or 'sin cambios'))
    if changes:
        cli.write(changes)

if APPLY:
    env.cr.commit()
    print('APLICADO')
else:
    env.cr.rollback()
    print('SIMULACIÓN (rollback). Usa APPLY=1 para aplicar.')
