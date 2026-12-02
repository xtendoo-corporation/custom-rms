def post_init_hook(env):
    """Idempotente: rellena las facturas aún no enviadas al SII cuya
    descripción es '/' o está vacía."""
    moves = env["account.move"].search(
        [
            (
                "move_type",
                "in",
                ("in_invoice", "in_refund", "out_invoice", "out_refund"),
            ),
            ("sii_description", "in", ("/", False, "")),
            ("aeat_state", "in", ("not_sent", False)),
        ]
    )
    for move in moves:
        text = move._rms_sii_default_description()
        if text:
            move.sii_description = text
