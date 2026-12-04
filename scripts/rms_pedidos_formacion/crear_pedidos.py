# -*- coding: utf-8 -*-
"""Pedidos de compra de FORMACIÓN (RMS PROAUDIO, compañía 1) para replicar
pedido -> recepción -> factura con las facturas modelo de 05-operativa-compras.

Se ejecuta con `odoo shell --no-http -d <BD> < crear_pedidos.py`. El runner
antepone `MODE = '...'` (y opcionalmente `MEYER_PARTNER_ID = n`):

  MODE = 'check'   (por defecto) crea, verifica y hace ROLLBACK de todo.
  MODE = 'apply'   crea (idempotente), confirma, commit; luego simula
                   «Crear factura» con rollback y comprueba que no queda nada.
  MODE = 'status'  solo lectura: lista lo ya creado.
  MODE = 'revert'  cancela y borra los pedidos FORMACIÓN creados por el script
                   (solo si no tienen factura ni recepción validada).

Idempotencia: un pedido se identifica por (partner_id, partner_ref, origin).
No toca facturas, no valida recepciones, no crea lotes, no envía nada.
"""
import json

MODE = globals().get("MODE", "check")
MEYER_PARTNER_ID = globals().get("MEYER_PARTNER_ID")  # sin él, Meyer queda pendiente
MARK = "FORMACIÓN"
NOTE = ("<p><b>FORMACIÓN</b> — pedido modelo creado para la formación de María "
        "(pedido de compra → recepción → factura). Se puede borrar. Ref. original RMS: %s.</p>")

# key: (nombre partner/VAT, divisa, fecha pedido, partner_ref, ref RMS, líneas, esperado)
# líneas: (referencia interna, cantidad, precio unitario, % descuento)
DEFS = [
    dict(key="01-3KW", vat="B91770784", cur="EUR", date="2026-10-30 10:00:00",
         partner_ref="G26/227", rms="4385",
         lines=[("FC4LEOPARD", 11, 656.00, 0)],
         exp=(7216.00, 1515.36, 8731.36)),
    dict(key="10-LUMINEX", vat="BE0476793897", cur="EUR", date="2026-11-16 10:00:00",
         partner_ref="S06756", rms="4379",
         lines=[("LU 01 00106-1G-PoE", 8, 2300.00, 50)],
         exp=(9200.00, 0.0, 9200.00)),
    dict(key="11-DIGICO", vat="GB915995282", cur="GBP", date="2026-11-16 11:00:00",
         partner_ref="108879", rms="4412",
         lines=[("PAC-Q225-WS", 2, 90.00, 0), ("X-Q225-WS", 2, 13230.99, 0),
                ("X-MQ-RACK", 2, 2868.14, 0), ("MOD-DMI-WAVES", 1, 541.94, 0),
                ("MOD-DMI-AVB", 1, 607.46, 0), ("MOD-DMI-DANTE2", 2, 607.465, 0)],
         exp=(34742.59, 0.0, 34742.59)),
    dict(key="12-MEYER", partner_id=MEYER_PARTNER_ID, cur="USD", date="2026-11-12 10:00:00",
         partner_ref="102313", rms="4407",
         lines=[("40.274.969.01", 12, 64.00, 3), ("09.274.001.01", 12, 1468.00, 3),
                ("09.297.001.07", 12, 2284.00, 3)],
         exp=(44418.24, 0.0, 44418.24)),
]

env = env(context=dict(env.context, allowed_company_ids=[1], tracking_disable=True))
CO = env["res.company"].browse(1)
PO = env["purchase.order"]
Move = env["account.move"]
dani = env["res.users"].search([("login", "=", "dani@rmsproaudio.com")], limit=1)
rep = {"mode": MODE, "created": [], "skipped": [], "pending": [], "errors": []}


def origin_of(d):
    return "%s pedido RMS %s" % (MARK, d["rms"])


def find_partner(d):
    P = env["res.partner"]
    if d.get("partner_id"):
        return P.browse(d["partner_id"]).exists()
    if not d.get("vat"):
        return P
    return P.search([("vat", "=", d["vat"]), ("active", "=", True)], limit=1)


def find_po(d, partner):
    return PO.search([("partner_id", "=", partner.id), ("partner_ref", "=", d["partner_ref"]),
                      ("origin", "=", origin_of(d))])


def snapshot(po):
    return dict(id=po.id, name=po.name, state=po.state, partner=po.partner_id.name,
                partner_id=po.partner_id.id, cur=po.currency_id.name, partner_ref=po.partner_ref,
                origin=po.origin, date=str(po.date_order), fp=po.fiscal_position_id.name,
                untaxed=po.amount_untaxed, tax=po.amount_tax, total=po.amount_total,
                picking_type=po.picking_type_id.display_name,
                pickings=[(p.id, p.name, p.state) for p in po.picking_ids],
                invoices=po.invoice_ids.ids,
                lines=[(l.product_id.default_code, l.product_qty, l.price_unit, l.discount,
                        l.tax_ids.mapped("name"), l.price_subtotal) for l in po.order_line])


# Ficha del tercero de Meyer: valores previos (snapshot en ~/backups/rms) que restaura el revert
FICHA_PRE = {23394: dict(fp=False, cur=False)}
FICHA_PAYABLE_ID = 816  # cuenta a pagar 400000000: no se toca, solo se comprueba


def ajustar_ficha(partner):
    """Posición fiscal Extra-community y divisa de compra USD, sin tocar nada más."""
    pc = partner.with_company(CO)
    fp = env["account.fiscal.position"].search([("name", "=", "Extra-community"), ("company_id", "=", 1)], limit=1)
    usd = env["res.currency"].search([("name", "=", "USD")], limit=1)
    payable = pc.property_account_payable_id.id
    if not pc.property_account_position_id:
        pc.property_account_position_id = fp
    if not pc.property_purchase_currency_id:
        pc.property_purchase_currency_id = usd
    if pc.property_account_payable_id.id != payable:
        raise ValueError("la cuenta a pagar ha cambiado")
    rep.setdefault("ficha", []).append((partner.id, pc.property_account_position_id.name,
                                        pc.property_purchase_currency_id.name,
                                        pc.property_account_payable_id.code))


def create(d):
    partner = find_partner(d)
    if not partner:
        rep["pending"].append((d["key"], "tercero no encontrado / no indicado"))
        return
    if d.get("partner_id") and not find_po(d, partner):
        ajustar_ficha(partner)
    if find_po(d, partner):
        rep["skipped"].append((d["key"], find_po(d, partner).name))
        return
    lines = []
    for code, qty, price, disc in d["lines"]:
        prod = env["product.product"].search([("default_code", "=", code), ("active", "=", True)])
        if len(prod) != 1:
            rep["pending"].append((d["key"], "producto %s: %d coincidencias" % (code, len(prod))))
            return
        lines.append((0, 0, dict(product_id=prod.id, product_qty=qty, price_unit=price, discount=disc)))
    cur = env["res.currency"].search([("name", "=", d["cur"])], limit=1)
    vals = dict(partner_id=partner.id, currency_id=cur.id, date_order=d["date"],
                partner_ref=d["partner_ref"], origin=origin_of(d), note=NOTE % d["rms"],
                company_id=1, user_id=dani.id, order_line=lines)
    po = PO.create(vals)
    po.flush_recordset()
    got = (po.amount_untaxed, po.amount_tax, po.amount_total)
    if any(abs(a - b) > 0.005 for a, b in zip(got, d["exp"])):
        raise ValueError("%s: importes %s != factura %s" % (d["key"], got, d["exp"]))
    po.button_confirm()
    if po.state != "purchase":
        raise ValueError("%s: no queda en estado purchase (%s)" % (d["key"], po.state))
    if not po.picking_ids:
        raise ValueError("%s: sin recepción" % d["key"])
    rep["created"].append(snapshot(po))


def simulate_invoices(receive=False):
    """Crea la factura desde cada pedido y lo deshace todo (rollback)."""
    out = []
    for po in PO.search([("origin", "like", MARK + " pedido RMS")]):
        if receive:
            # Política «según recepción»: se simula como si todo estuviera recibido
            # (sin lotes: se fuerza «según pedido» solo dentro de esta simulación, que se deshace).
            po.order_line.product_id.product_tmpl_id.write({"purchase_method": "purchase"})
            env.flush_all()
            po.order_line._compute_qty_invoiced()
        res = po.action_create_invoice()
        mv = Move.browse(res["res_id"]) if res.get("res_id") else Move.search(res["domain"])
        out.append(dict(po=po.name, move_type=mv.move_type, partner=mv.partner_id.name,
                        cur=mv.currency_id.name, untaxed=mv.amount_untaxed, tax=mv.amount_tax,
                        total=mv.amount_total, state=mv.state, ref=mv.ref,
                        fp=mv.fiscal_position_id.name, lines=len(mv.invoice_line_ids)))
    return out


def counts():
    return dict(po=PO.search_count([]), picking=env["stock.picking"].search_count([]),
                move_in=Move.search_count([("move_type", "in", ("in_invoice", "in_refund"))]),
                move_all=Move.search_count([]), po_max=max(PO.search([]).ids or [0]))


if MODE == "status":
    env.cr.execute("SET TRANSACTION READ ONLY")
    rep["pos"] = [snapshot(p) for p in PO.search([("origin", "like", MARK + " pedido RMS")])]
    rep["counts"] = counts()
elif MODE in ("check", "apply"):
    rep["before"] = counts()
    try:
        for d in DEFS:
            create(d)
        env.cr.flush()
        if MODE == "apply":
            env.cr.commit()
            rep["after_apply"] = counts()
        # Simulación «Crear factura» y rollback (en check deshace también la creación)
        rep["invoice_simulation_sin_recibir"] = simulate_invoices()
        env.cr.rollback()  # deshace la simulación anterior (y, en check, la creación)
        if MODE == "check":
            for d in DEFS:
                create(d)
        rep["invoice_simulation_tras_recibir"] = simulate_invoices(receive=True)
    except Exception as e:  # noqa
        rep["errors"].append(repr(e))
    finally:
        env.cr.rollback()
    env.invalidate_all()
    rep["after_rollback"] = counts()
    rep["pos"] = [snapshot(p) for p in PO.search([("origin", "like", MARK + " pedido RMS")])]
elif MODE == "revert":
    for po in PO.search([("origin", "like", MARK + " pedido RMS")]):
        if po.invoice_ids or any(p.state == "done" for p in po.picking_ids):
            rep["errors"].append("%s: tiene factura o recepción validada, no se toca" % po.name)
            continue
        pickings = po.picking_ids
        pickings.action_cancel()
        po.button_cancel()
        info = (po.id, po.name)
        pickings.unlink()
        po.unlink()
        rep["created"].append(dict(deleted=info))
    for pid, pre in FICHA_PRE.items():  # restaura la ficha si seguimos viendo lo que puso el script
        pc = env["res.partner"].browse(pid).with_company(CO)
        if pc.property_account_position_id.name == "Extra-community" and not pre["fp"]:
            pc.property_account_position_id = False
        if pc.property_purchase_currency_id.name == "USD" and not pre["cur"]:
            pc.property_purchase_currency_id = False
        rep.setdefault("ficha_restaurada", []).append(pid)
    env.cr.commit()
    rep["after"] = counts()
print("@@JSON@@" + json.dumps(rep, default=str, ensure_ascii=False) + "@@END@@")
