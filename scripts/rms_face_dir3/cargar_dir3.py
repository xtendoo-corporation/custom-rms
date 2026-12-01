"""Carga de los DIR3 de FACe en los 3 clientes RMS con ficha DIR3. IDEMPOTENTE.

Usa el núcleo de Odoo (l10n_es_edi_facturae): cada código DIR3 es un contacto hijo
tipo «FACe Center» (facturae_ac) con código y roles 01 Fiscal / 02 Receptor / 03 Pagador.

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK):
    APPLY=1 odoo shell -d <bd> < cargar_dir3.py    # aplica (solo con OK de Dani)
    odoo shell -d <bd> < cargar_dir3.py            # simulación

Fuente: correo de Sandra 1-dic-2026 (UID 342) + fichas Sage. NO configura RTVE, Origen Murcia ni Praia da Vitória
(van por la plataforma propia del cliente; Praia es portuguesa).
"""
import os

APPLY = bool(os.environ.get('APPLY'))

# (NIF, nombre comercial, dirección centro, [(código DIR3, nombre del centro, roles)])
CLIENTES = [
    ('G97544829', {'street': 'Avda. del Professor López Piñero 1', 'zip': '46013', 'city': 'Valencia', 'state': 'V'},
     [('A10018358', 'Oficina Contable / Órgano gestor / Unidad tramitadora', ('01', '02', '03'))]),
    ('Q5855372H', {'street': 'C/ Motors 122-130', 'zip': '08040', 'city': 'Barcelona', 'state': 'B'},
     [('A09018876', "Intervenció General", ('01',)),
      ('A09002976', "Departament d'Ensenyament", ('02', '03'))]),
    ('P4109500A', {'street': 'Plaza Gibaxa s/n', 'zip': '41710', 'city': 'Utrera', 'state': 'SE'},
     [('GE0000394', 'Oficina contable', ('01',)),
      ('LA0008157', 'Órgano gestor', ('02',)),
      ('LA0009684', 'Unidad tramitadora', ('03',))]),
]

Partner = env['res.partner'].with_context(lang='es_ES', active_test=False)
Role = env['l10n_es_edi_facturae.ac_role_type']
es = env.ref('base.es')
out = []


def log(msg):
    out.append(msg)
    print(msg)


for vat, addr, centros in CLIENTES:
    # el cliente es el contacto raíz con ese NIF (hay hijos «contact» con el mismo NIF: se ignoran)
    cands = Partner.search([('vat', 'in', (vat, 'ES' + vat)), ('parent_id', '=', False), ('type', '=', 'contact')])
    if len(cands) != 1:
        log('%s: OMITIDO, %d candidatos raíz' % (vat, len(cands)))
        continue
    cli = cands
    state = env['res.country.state'].search([('country_id', '=', es.id), ('code', '=', addr['state'])], limit=1)
    if cli.invoice_edi_format != 'es_facturae':
        cli.invoice_edi_format = 'es_facturae'
        log('%s %s: invoice_edi_format = es_facturae' % (vat, cli.name))
    for code, nombre, roles in centros:
        ac = cli.child_ids.filtered(lambda c: c.type == 'facturae_ac' and c.l10n_es_edi_facturae_ac_center_code == code)
        role_ids = Role.search([('code', 'in', roles)])
        assert len(role_ids) == len(roles), roles
        vals = {
            'name': '%s (%s)' % (nombre, code), 'type': 'facturae_ac', 'parent_id': cli.id,
            'l10n_es_edi_facturae_ac_center_code': code,
            'l10n_es_edi_facturae_ac_role_type_ids': [(6, 0, role_ids.ids)],
            'street': addr['street'], 'zip': addr['zip'], 'city': addr['city'],
            'state_id': state.id, 'country_id': es.id,
        }
        if ac:
            ac.write(vals)
            log('%s: centro %s ya existía (id %s), actualizado' % (vat, code, ac[:1].id))
        else:
            ac = Partner.create(vals)
            log('%s: centro %s creado (id %s) roles %s' % (vat, code, ac.id, roles))

if APPLY:
    env.cr.commit()
    log('COMMIT')
else:
    env.cr.rollback()
    log('SIMULACIÓN: ROLLBACK')
