"""Crea en un CLON un usuario de prueba con los MISMOS grupos que Sandra (para probar antes/después sin tocar a Sandra).
    ODOO_CLONE=1 [APPLY=1] odoo shell -d <clon> --no-http < usuario_prueba.py      (NO usar en producción)
"""
import os

assert os.environ.get('ODOO_CLONE'), 'solo en clones: define ODOO_CLONE=1'
s = env['res.users'].search([('login', '=', 'sandra@rmsproaudio.com')], limit=1)
t = env['res.users'].with_context(active_test=False).search([('login', '=', 'test_albaranes@example.com')], limit=1)
if not t:
    t = env['res.users'].create({'name': 'ZZ Test albaranes (copia de Sandra)', 'login': 'test_albaranes@example.com',
                                 'company_id': s.company_id.id, 'company_ids': [(6, 0, s.company_ids.ids)],
                                 'group_ids': [(6, 0, s.group_ids.ids)]})
print('## usuario de prueba id=%s grupos=%d (Sandra %d) iguales=%s' % (t.id, len(t.group_ids), len(s.group_ids), t.group_ids == s.group_ids))
if os.environ.get('APPLY'):
    env.cr.commit()
else:
    env.cr.rollback()
