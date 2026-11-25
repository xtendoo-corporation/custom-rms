"""B5 · Series de facturación Sage -> diarios de venta Odoo 19 (con secuencia de rectificativas).

HOST:   python3 -I journals.py build --src ~/Documentos/rms/sage/normalizado --out ~/Documentos/rms/sage
        -> mapeo_series.csv (`;`, UTF-8 BOM) que revisa Jorge.
ODOO:   docker cp mapeo_series.csv odoo_19-odoo-1:/tmp/
        docker exec -i -e APPLY=1 odoo_19-odoo-1 odoo shell -d <bd> --no-http < journals.py
Variables: APPLY=1 aplica (si no, simula y hace rollback); MAP_DIR (def. /tmp);
COMPANIES ("1,2,3" o nombres; def. todas las compañías).

D9 (pendiente) = qué hacer con la serie R (rectificativas). Se resuelve SOLO editando el CSV:
  - R con crear=N (por defecto): las rectificativas salen con la secuencia de rectificativas
    (refund_sequence=S) de cada diario A/D/E/F.
  - R con crear=S: además se crea un diario de venta propio "R".
xmlid sage_mig.<cia>_journal_<serie>.

Diario INV (plantilla de Odoo, xmlid account.<cia>_sale): tras crear los de Sage se RETIRA, para que solo
queden los de RMS (A, D, E, F). Sin apuntes se borra; con apuntes (p. ej. facturas de prueba del sandbox)
se archiva y se renombra "INV (plantilla Odoo, archivado)" y se avisa. Es idempotente.

Serie GR (Garantías): decisión de Dani, NO se crea (EXCLUDED_SERIES). `build` no la escribe y `run`
retira el diario GR si una carga anterior lo creó (solo si tiene xmlid sage_mig: sin apuntes se borra;
con apuntes se archiva). Es idempotente.
"""
import csv
import os
import re
import sys
from collections import Counter

MODULE = "sage_mig"
MAP_FILE = "mapeo_series.csv"
EXCLUDED_SERIES = ("GR",)        # no se crea nunca; si ya existe (xmlid sage_mig) se retira
COLS = ["serie", "nombre_sage", "codigo_diario", "nombre_diario", "tipo", "refund_sequence",
        "crear", "nota"]


def clean(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def build(src, out):
    f = next(os.path.join(src, x) for x in sorted(os.listdir(src)) if "Series facturacion" in x)
    with open(f, encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.reader(fh) if any(c.strip() for c in r)][1:]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, MAP_FILE), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, COLS, delimiter=";")
        w.writeheader()
        for code, name in ((r[0].strip(), clean(r[1])) for r in rows if r[0].strip().upper() not in EXCLUDED_SERIES):
            is_r = code.upper() == "R"
            w.writerow({
                "serie": code, "nombre_sage": name, "codigo_diario": code[:5],
                "nombre_diario": name, "tipo": "sale", "refund_sequence": "S",
                "crear": "N" if is_r else "S",
                "nota": ("D9 pendiente: rectificativas. N = usan la secuencia de rectificativas de los "
                         "diarios A/D/E/F; S = crea diario propio R") if is_r else
                        "Sin dato de uso en el export: se propone crear todas",
            })
    print(f"series={len([r for r in rows if r[0].strip().upper() not in EXCLUDED_SERIES])} -> {os.path.join(out, MAP_FILE)}")


def _xid(env, name, model, res_id=None):
    imd = env["ir.model.data"]
    rec = imd.search([("module", "=", MODULE), ("name", "=", name)], limit=1)
    if rec:
        return env[rec.model].browse(rec.res_id).exists()
    if res_id:
        imd.create({"module": MODULE, "name": name, "model": model,
                    "res_id": res_id, "noupdate": True})
    return None


ARCHIVED_NAME = "INV (plantilla Odoo, archivado)"


def retire_default_sales(env, co, note, need_sage=True):
    """Retira el diario de venta INV de la plantilla (xmlid account.<id>_sale); con need_sage solo si ya existe algún diario de Sage."""
    Journal = env["account.journal"].with_context(active_test=False)
    if need_sage and not Journal.search_count([("company_id", "=", co.id), ("type", "=", "sale"), ("code", "!=", "INV")]):
        return
    xi = env["ir.model.data"].search([("module", "=", "account"), ("name", "=", f"{co.id}_sale"),
                                      ("model", "=", "account.journal")], limit=1)
    inv = Journal.browse(xi.res_id).exists() if xi else Journal
    if not inv or inv.company_id != co or inv.code != "INV" or inv.type != "sale":
        return
    used = env["account.move"].with_context(active_test=False).search_count([("journal_id", "=", inv.id)]) or \
        env["account.move.line"].search_count([("journal_id", "=", inv.id)])
    if used:
        if inv.active or inv.name != ARCHIVED_NAME:
            inv.write({"active": False, "name": ARCHIVED_NAME})
            note("archivado", f"{co.name}: diario INV con apuntes; archivado, NO borrado")
        else:
            note("sin_cambios", f"{co.name}: diario INV ya archivado")
        return
    inv.unlink()
    note("retirado", f"{co.name}: diario INV de plantilla borrado")


def run(env):
    apply_ = os.environ.get("APPLY") == "1"
    with open(os.path.join(os.environ.get("MAP_DIR", "/tmp"), MAP_FILE),
              encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    sel = [s.strip() for s in os.environ.get("COMPANIES", "").split(",") if s.strip()]
    companies = env["res.company"].search([])
    if sel:
        companies = companies.filtered(lambda c: str(c.id) in sel or c.name in sel)
    Journal = env["account.journal"]
    cnt, detail = Counter(), []

    def note(kind, what):
        cnt[kind] += 1
        if kind != "sin_cambios":
            detail.append(f"{kind}: {what}")

    for co in companies:
        cslug = re.sub(r"[^a-z0-9]+", "_", co.name.lower())[:20]
        base = Journal.search([("company_id", "=", co.id), ("type", "=", "sale")], order="id", limit=1)
        for ex in EXCLUDED_SERIES:   # retirar el diario de una serie excluida creado por una carga anterior
            xex = f"{cslug}_journal_{re.sub(r'[^a-z0-9]+', '_', ex.lower())}"
            jx = _xid(env, xex, "account.journal")
            if jx:
                if env["account.move.line"].search_count([("journal_id", "=", jx.id)]) or \
                        env["account.move"].search_count([("journal_id", "=", jx.id)]):
                    if jx.active:
                        jx.active = False
                        note("archivado", f"{co.name}: diario {ex} con apuntes")
                    else:
                        note("sin_cambios", f"{co.name}: diario {ex} ya archivado")
                else:
                    jx.unlink()
                    note("retirado", f"{co.name}: diario {ex} borrado (serie excluida)")
        for r in rows:
            if r["crear"].strip().upper() != "S" or r["serie"].strip().upper() in EXCLUDED_SERIES:
                continue
            xname = f"{cslug}_journal_{re.sub(r'[^a-z0-9]+', '_', r['serie'].lower())}"
            want_refund = r["refund_sequence"].strip().upper() == "S"
            vals = {"name": r["nombre_diario"], "code": r["codigo_diario"], "type": r["tipo"],
                    "refund_sequence": want_refund, "company_id": co.id}
            j = _xid(env, xname, "account.journal")
            if not j:
                clash = Journal.search([("company_id", "=", co.id), ("code", "=", vals["code"])], limit=1)
                if clash:
                    note("conflicto", f"{co.name}: ya existe diario con código {vals['code']} sin xmlid sage_mig")
                    continue
                if r["tipo"] == "sale":
                    if not base.default_account_id:
                        note("conflicto", f"{co.name}: sin diario de venta base para copiar cuenta por defecto")
                        continue
                    vals["default_account_id"] = base.default_account_id.id
                j = Journal.with_company(co).create(vals)
                _xid(env, xname, "account.journal", j.id)
                note("creado", f"{co.name}: diario {vals['code']} ({vals['name']})")
                continue
            diff = {k: v for k, v in vals.items() if (j[k].id if hasattr(j[k], "id") else j[k]) != v}
            if diff:
                j.write(diff)
                note("actualizado", f"{co.name}: diario {vals['code']} {sorted(diff)}")
            else:
                note("sin_cambios", f"{co.name}: diario {vals['code']}")
        retire_default_sales(env, co, note)
    # sociedades fuera de COMPANIES (solo contabilidad, sin series de venta propias): fuera también el INV de plantilla
    for co in env["res.company"].search([]) - companies:
        retire_default_sales(env, co, note, need_sage=False)
    print(("APLICADO" if apply_ else "SIMULACION (rollback)"), dict(cnt))
    for d in detail[:200]:
        print("  ", d)
    if apply_:
        env.cr.commit()
    else:
        env.cr.rollback()


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "build":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    build(os.path.expanduser(a.src), os.path.expanduser(a.out))
else:
    try:
        _env = env  # noqa: F821
    except NameError:
        _env = None
    if _env is not None:
        run(_env)
