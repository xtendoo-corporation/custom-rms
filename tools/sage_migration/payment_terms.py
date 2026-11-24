"""B5 · Formas de pago Sage -> account.payment.term + account.payment.mode (Odoo 19).

Dos usos (mismo fichero, solo librería estándar):

1) HOST (genera la tabla de mapeo que revisa Jorge; no toca ninguna BD):
     python3 -I payment_terms.py build \
         --src ~/Documentos/rms/sage/normalizado --out ~/Documentos/rms/sage
   Escribe mapeo_formas_pago.csv y mapeo_modos_pago.csv (`;`, UTF-8 con BOM, abren
   bien en Excel). Jorge corrige columnas `crear`, `lineas`, `modo`...; se vuelve a cargar.

2) ODOO SHELL (carga idempotente; sin APPLY=1 simula y hace rollback):
     docker cp mapeo_formas_pago.csv  odoo_19-odoo-1:/tmp/
     docker cp mapeo_modos_pago.csv   odoo_19-odoo-1:/tmp/
     docker exec -i -e APPLY=1 odoo_19-odoo-1 odoo shell -d <bd> --no-http < payment_terms.py
   Variables: APPLY=1 aplica; MAP_DIR (def. /tmp); COMPANIES ("1,2,3" o nombres; def. todas).

Nunca borra: crea, actualiza o archiva (modos). xmlid sage_mig.<cia>_<tipo>_<codigo>.
La parte compartida de las 3 sociedades (plan RMS-ET-RJB) usa cia = "rmsetrjb"
para los plazos (account.payment.term sin compañía) y el slug de cada compañía
para los modos de pago (account.payment.mode es por compañía).
"""
import csv
import os
import re
import sys
from collections import Counter

MODULE = "sage_mig"
CIA_SHARED = "rmsetrjb"
MAP_TERMS = "mapeo_formas_pago.csv"
MAP_MODES = "mapeo_modos_pago.csv"

TERM_COLS = [
    "codigo", "nombre_sage", "usos_clientes_plan", "usos_proveedores_plan",
    "usos_ficha_proveedor", "usado", "familia_modo", "modo", "lineas",
    "estado_plazo", "crear", "xmlid", "nombre_odoo", "nota",
]
MODE_COLS = ["modo", "nombre", "origen", "metodo_odoo_actual", "metodo_destino_futuro",
             "crear", "nota"]

# modo -> (nombre, origen, destino futuro cuando se instalen los módulos de remesas)
MODES = [
    ("transferencia", "Transferencia bancaria", "TODAS", "account_banking_sepa_credit_transfer (SEPA CT)"),
    ("confirming", "Confirming", "TODAS", "l10n_es_payment_order_confirming_aef (si el banco usa AEF)"),
    ("compensacion", "Compensación", "TODAS", "manual (sin remesa)"),
    ("pagare", "Pagaré", "TODAS", "account_payment_order + método pagaré (a definir)"),
    ("transf_pagare", "Transferencia bancaria/pagaré", "TODAS", "SEPA CT + pagaré"),
    ("recibo", "Recibo", "TODAS", "account_banking_sepa_direct_debit (SEPA DD) si domicilian"),
    ("tarjeta", "Tarjeta de crédito", "derivado (@T)", "manual"),
    ("contrareembolso", "Contrareembolso", "derivado (@C)", "manual"),
    ("cheque", "Cheque / talón", "derivado (CH, TL)", "manual"),
]

# Reparto explícito de plazos que el parseo automático no sabe leer. "pct@dias|pct@dias"
OVERRIDES = {
    "01": ("25@0|25@30|25@60|25@90", "25% contado y resto a 30-60-90 (75% en tres tramos iguales)"),
}

# Jorge 24-nov: JN ('-'), JP ('-P-PAGARE') y RE ('Reposicion') se sustituyen por UN solo plazo 'Transferencia' de contado
# (100 % a 0 días = vencimiento en la fecha de factura) y modo de pago transferencia. Los tres códigos comparten xmlid.
SUSTITUIDOS_POR_TRANSFERENCIA = ("JN", "JP", "RE")
XMLID_TRANSFERENCIA = f"{MODULE}.{CIA_SHARED}_payterm_transferencia"

IMMEDIATE_WORDS = ("transferencia", "trasnferencia", "recibo", "contado", "prepago",
                   "anticipado", "contrareembolso", "tarjeta", "cheque", "compensacion",
                   "compensación")


def clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("\r", " ").replace("\n", " ")).strip()


def slug(code):
    c = code.strip().lower().replace("@", "at")
    return re.sub(r"[^a-z0-9]+", "_", c)


def mode_for(name):
    n = clean(name).lower()
    if "transf" in n or "trasnf" in n:
        return "transf_pagare" if ("pagar" in n) else "transferencia"
    if "confirming" in n:
        return "confirming"
    if "pagar" in n:
        return "pagare"
    if "recibo" in n or "giro" in n:
        return "recibo"
    if "compensa" in n:
        return "compensacion"
    if "tarjeta" in n:
        return "tarjeta"
    if "contrareembolso" in n:
        return "contrareembolso"
    if "cheque" in n or "talon" in n or "talón" in n:
        return "cheque"
    if "prepago" in n or "anticipado" in n:
        return "transferencia"
    return ""


def parse_plazos(code, name):
    """Devuelve (lineas, estado, nota). lineas = 'pct@dias|pct@dias'."""
    if code in OVERRIDES:
        return OVERRIDES[code][0], "override", OVERRIDES[code][1]
    n = clean(name).lower()
    if n in ("", "-"):
        return "", "pendiente_Jorge", "Nombre vacío en Sage ('-'): no se puede deducir el plazo"
    if "%" in n or "meses" in n or "semana" in n or "julio" in n or "pagos iguales" in n:
        return "", "manual", "Reparto por porcentajes / meses / calendario: definirlo a mano"
    nums = [int(x) for x in re.findall(r"(?<![\d.,])\d{1,3}(?![\d%])", n)]
    if nums:
        if len(nums) == 1:
            return f"100@{nums[0]}", "auto", ""
        k = len(nums)
        base = round(100.0 / k, 2)
        pcts = [base] * (k - 1) + [round(100 - base * (k - 1), 2)]
        lin = "|".join(f"{p:g}@{d}" for p, d in zip(pcts, nums))
        return lin, "auto", f"{k} vencimientos iguales"
    if any(w in n for w in IMMEDIATE_WORDS):
        return "100@0", "inmediato_supuesto", "Sin plazo en el nombre: se supone pago inmediato"
    return "", "manual", "Sin plazo deducible del nombre"


def _read_csv(path, delim):
    with open(path, encoding="utf-8", newline="") as f:
        return [r for r in csv.reader(f, delimiter=delim) if any(c.strip() for c in r)]


# --------------------------------------------------------------------------- HOST
def build(src, out):
    pick = lambda pat: next(os.path.join(src, f) for f in sorted(os.listdir(src)) if pat in f)
    cat = {}
    for r in _read_csv(pick("Formas de pago RMS-ET-RJB"), ",")[1:]:
        cat[r[0].strip()] = clean(r[1])
    # usos en el plan de cuentas (col. 'Forma pago'): clientes 43x, proveedores 40x/41x
    cli, prov, ficha = Counter(), Counter(), Counter()
    plan = _read_csv(pick("Plan de cuentas RMS-ET-RJB"), ",")
    h = [x.strip() for x in plan[0]]
    ip = h.index("Forma pago")
    for r in plan[1:]:
        fp = r[ip].strip() if len(r) > ip else ""
        if not fp:
            continue
        (cli if r[0].startswith("43") else prov if r[0][:2] in ("40", "41") else Counter())[fp] += 1
    for f in ("Proveedores RMS-ET-RJB", "Proveedores EUROPE CHECK"):
        rows = _read_csv(pick(f), ";")
        hh = [x.strip() for x in rows[0]]
        i = hh.index("Código de forma de pago")
        for r in rows[1:]:
            if len(r) > i and r[i].strip():
                ficha[r[i].strip()] += 1
    # días de pago: ¿se usan?
    rows = _read_csv(pick("Proveedores RMS-ET-RJB"), ";")
    hh = [x.strip() for x in rows[0]]
    d1, d2 = hh.index("Día de pago 1"), hh.index("Día de pago 2")
    dias = sum(1 for r in rows[1:] if len(r) > d2 and (r[d1].strip() or r[d2].strip()))

    codes = sorted(set(cat) | set(cli) | set(prov) | set(ficha))
    trows = []
    for c in codes:
        name = cat.get(c, "")
        used = (cli[c] + prov[c] + ficha[c]) > 0
        lin, est, nota = parse_plazos(c, name)
        if c not in cat:
            est, nota = "sin_catalogo", "Código usado pero ausente del catálogo de formas de pago"
            lin = ""
        mk = mode_for(name)
        crear = "S" if (used and lin) else "N"
        sustituido = c in SUSTITUIDOS_POR_TRANSFERENCIA
        if sustituido:
            lin, est, mk, crear = "100@0", "sustituido_transferencia", "transferencia", "S"
            nota = "Jorge 24-nov: JN, JP y RE se sustituyen por Transferencia (de contado, vencimiento = fecha de factura)"
        trows.append({
            "codigo": c, "nombre_sage": name, "usos_clientes_plan": cli[c],
            "usos_proveedores_plan": prov[c], "usos_ficha_proveedor": ficha[c],
            "usado": "S" if used else "N", "familia_modo": mk, "modo": mk if used else mk,
            "lineas": lin, "estado_plazo": est, "crear": crear,
            "xmlid": XMLID_TRANSFERENCIA if sustituido else f"{MODULE}.{CIA_SHARED}_payterm_{slug(c)}",
            "nombre_odoo": "Transferencia" if sustituido else (f"[{c}] {name}" if name else f"[{c}]"), "nota": nota,
        })
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, MAP_TERMS), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, TERM_COLS, delimiter=";")
        w.writeheader()
        w.writerows(trows)
    with open(os.path.join(out, MAP_MODES), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, MODE_COLS, delimiter=";")
        w.writeheader()
        for k, n, o, dest in MODES:
            w.writerow({"modo": k, "nombre": n, "origen": o,
                        "metodo_odoo_actual": "manual (account_payment_order no instalado)",
                        "metodo_destino_futuro": dest, "crear": "S", "nota": ""})
    used = [r for r in trows if r["usado"] == "S"]
    print(f"catalogo={len(cat)} codigos_total={len(codes)} usados={len(used)} "
          f"con_plazo_crear={sum(r['crear']=='S' for r in trows)} "
          f"usados_sin_plazo={[r['codigo'] for r in used if not r['lineas']]} "
          f"filas_con_dia_de_pago={dias}")


# --------------------------------------------------------------------------- ODOO
class Report:
    def __init__(self):
        self.c = Counter()
        self.detail = []

    def add(self, kind, what, note=""):
        self.c[kind] += 1
        if kind != "sin_cambios":
            self.detail.append(f"{kind}: {what} {note}".strip())


def _xid(env, name, model, res_id=None):
    """Lee o crea el xmlid sage_mig.<name>. Devuelve el registro o None."""
    imd = env["ir.model.data"]
    rec = imd.search([("module", "=", MODULE), ("name", "=", name)], limit=1)
    if rec:
        return env[rec.model].browse(rec.res_id).exists()
    if res_id:
        imd.create({"module": MODULE, "name": name, "model": model,
                    "res_id": res_id, "noupdate": True})
    return None


def _parse_lines(spec):
    out = []
    for part in spec.split("|"):
        p, d = part.split("@")
        out.append((float(p), int(d)))
    assert abs(sum(p for p, _ in out) - 100.0) < 0.005, f"reparto no suma 100: {spec}"
    return out


def _term_signature(term):
    return [(round(l.value_amount, 2), l.nb_days) for l in term.line_ids.sorted("id")
            if l.value == "percent" and l.delay_type == "days_after"], term.name


def load_terms(env, rows, rep):
    Term = env["account.payment.term"]
    for r in rows:
        if r["crear"].strip().upper() != "S":
            continue
        if not r["lineas"].strip():
            rep.add("ignorado", f"plazo {r['codigo']}", "(sin líneas definidas)")
            continue
        lines = _parse_lines(r["lineas"])
        name = r["nombre_odoo"]
        xname = r["xmlid"].split(".", 1)[1]
        vals_lines = [(0, 0, {"value": "percent", "value_amount": p,
                              "delay_type": "days_after", "nb_days": d}) for p, d in lines]
        term = _xid(env, xname, "account.payment.term")
        if not term:
            term = Term.create({"name": name, "line_ids": vals_lines})
            _xid(env, xname, "account.payment.term", term.id)
            rep.add("creado", f"plazo {r['codigo']}")
            continue
        sig_lines, sig_name = _term_signature(term)
        if sig_lines == [(round(p, 2), d) for p, d in lines] and sig_name == name:
            rep.add("sin_cambios", f"plazo {r['codigo']}")
        else:
            term.write({"name": name, "line_ids": [(5, 0, 0)] + vals_lines})
            rep.add("actualizado", f"plazo {r['codigo']}")


def load_modes(env, rows, companies, rep):
    Mode = env["account.payment.mode"]
    Method = env["account.payment.method"]
    methods = {"inbound": Method.search([("code", "=", "manual"), ("payment_type", "=", "inbound")], limit=1),
               "outbound": Method.search([("code", "=", "manual"), ("payment_type", "=", "outbound")], limit=1)}
    for co in companies:
        cslug = slug(co.name)[:20]
        for r in rows:
            if r["crear"].strip().upper() != "S":
                continue
            for direction in ("inbound", "outbound"):
                xname = f"{cslug}_paymode_{r['modo']}_{'in' if direction == 'inbound' else 'out'}"
                vals = {"name": r["nombre"], "company_id": co.id,
                        "payment_method_id": methods[direction].id,
                        "bank_account_link": "variable"}
                mode = _xid(env, xname, "account.payment.mode")
                if not mode:
                    mode = Mode.create(vals)
                    _xid(env, xname, "account.payment.mode", mode.id)
                    rep.add("creado", f"modo {r['modo']} {direction} {co.name}")
                    continue
                diff = {k: v for k, v in vals.items()
                        if (mode[k].id if hasattr(mode[k], "id") else mode[k]) != v}
                if diff:
                    mode.write(diff)
                    rep.add("actualizado", f"modo {r['modo']} {direction} {co.name}")
                else:
                    rep.add("sin_cambios", f"modo {r['modo']} {direction} {co.name}")


def run(env):
    apply_ = os.environ.get("APPLY") == "1"
    mdir = os.environ.get("MAP_DIR", "/tmp")
    sel = [s.strip() for s in os.environ.get("COMPANIES", "").split(",") if s.strip()]
    companies = env["res.company"].search([])
    if sel:
        companies = companies.filtered(lambda c: str(c.id) in sel or c.name in sel)
    with open(os.path.join(mdir, MAP_TERMS), encoding="utf-8-sig", newline="") as f:
        terms = list(csv.DictReader(f, delimiter=";"))
    with open(os.path.join(mdir, MAP_MODES), encoding="utf-8-sig", newline="") as f:
        modes = list(csv.DictReader(f, delimiter=";"))
    if not env["ir.module.module"].search([("name", "=", "account_payment_mode"), ("state", "=", "installed")]):
        print("AVISO: account_payment_mode no instalado: se omiten los modos de pago (mapeo preparado)")
        modes = []
    rep = Report()
    load_terms(env, terms, rep)
    load_modes(env, modes, companies, rep)
    print(("APLICADO" if apply_ else "SIMULACION (rollback)"), dict(rep.c))
    for d in rep.detail[:400]:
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
        _env = env  # noqa: F821  (global del odoo shell)
    except NameError:
        _env = None
    if _env is not None:
        run(_env)
