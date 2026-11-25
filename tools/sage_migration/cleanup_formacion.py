"""Retira de una BD de ensayo los datos de prueba de la formación/guía (prefijo «FORM - » / «FORM-»).

ODOO:   docker exec -i -e APPLY=1 odoo_19-odoo-1 odoo shell -d <bd> --no-http < cleanup_formacion.py
Sin APPLY=1 simula y hace rollback. Idempotente.
Reglas: nunca toca registros con xmlid sage_mig (lo importado de Sage). Se intenta borrar; si tiene dependencias
(asientos, stock...) se archiva (partners, tarifas, productos) o se deja y se avisa (lotes, categorías).
NO toca las cuentas analíticas «FORM-…» (cuentas con apuntes analíticos; decisión del orquestador/Dani).
"""
import os
from collections import Counter

apply_ = os.environ.get("APPLY") == "1"
cnt, rows = Counter(), []


def sage(rec):
    return bool(env["ir.model.data"].search_count([("module", "=", "sage_mig"), ("model", "=", rec._name), ("res_id", "=", rec.id)]))


def retire(rec, label, archive=True):
    if not rec.exists():
        return
    desc = f"{rec._name} {rec.id} {label}"
    if sage(rec):
        cnt["sage_omitido"] += 1
        return
    try:
        with env.cr.savepoint():
            rec.unlink()
        cnt["borrado"] += 1
        rows.append(f"borrado: {desc}")
        return
    except Exception as e:  # dependencias
        why = str(e).strip().splitlines()[0][:90]
    if archive and "active" in rec._fields:
        if rec.active:
            rec.active = False
            cnt["archivado"] += 1
            rows.append(f"archivado: {desc} ({why})")
        else:
            cnt["ya_archivado"] += 1
            rows.append(f"ya archivado, no se puede borrar: {desc} ({why})")
    else:
        cnt["no_borrable"] += 1
        rows.append(f"se deja: {desc} ({why})")


A = dict(active_test=False)
partners = env["res.partner"].with_context(**A).search([("name", "=like", "FORM - %")])
for b in env["res.partner.bank"].search([("partner_id", "in", partners.ids)]):
    retire(b, b.acc_number)
for p in partners:
    retire(p, p.name)
for pl in env["product.pricelist"].with_context(**A).search([("name", "=like", "FORM-%")]):
    retire(pl, pl.name)
for lot in env["stock.lot"].search([("name", "=like", "FORM-%")]):
    if env["stock.move.line"].search_count([("lot_id", "=", lot.id)]):
        cnt["se_deja"] += 1
        rows.append(f"se deja: stock.lot {lot.id} {lot.name} (movimientos de stock; su producto FORM- queda archivado)")
        continue
    retire(lot, lot.name, archive=False)
for t in env["product.template"].with_context(**A).search([("name", "=like", "FORM-%")]):
    retire(t, t.name)
for c in env["product.category"].search([("name", "=like", "FORM%")]):
    if env["product.template"].with_context(**A).search_count([("categ_id", "=", c.id)]):
        cnt["se_deja"] += 1
        rows.append(f"se deja: product.category {c.id} {c.complete_name} (tiene productos)")
        continue
    retire(c, c.complete_name, archive=False)
print("APLICADO" if apply_ else "SIMULACION", dict(cnt))
for r in rows:
    print("  ", r)
if apply_:
    env.cr.commit()
else:
    env.cr.rollback()
