"""Configuracion Intrastat en la copia (IDEMPOTENTE): posiciones fiscales UE marcadas como Intrastat (el estandar no las trae marcadas)."""
for cid in (1,2,3):
    for name, val in (('Intra-community','b2b'),('EU private','b2c')):
        for f in env['account.fiscal.position'].search([('name','=',name),('company_id','=',cid)]):
            if f.intrastat != val: print('fp', cid, name, f.intrastat, '->', val); f.intrastat = val
env.cr.commit()
# Incoterm por defecto de la compañía: EXW (el de las facturas Luminex/DiGiCo/Meyer de las que se parte)
exw = env['account.incoterms'].search([('code','=','EXW')], limit=1)
for cid in (1,2,3):
    c = env['res.company'].browse(cid)
    if not c.incoterm_id: c.incoterm_id = exw; print('incoterm EXW en cia', cid)
# recalcula el campo almacenado en facturas ya existentes (si la posicion se marco despues de crearlas)
Mv = env['account.move']
bad = Mv.search([('fiscal_position_id.intrastat','in',('b2b','b2c')),('intrastat_fiscal_position','=',False)])
if bad:
    bad.modified(['fiscal_position_id']); bad.flush_recordset(); print('recalculadas', len(bad))
    env.cr.commit()
env.cr.commit()
