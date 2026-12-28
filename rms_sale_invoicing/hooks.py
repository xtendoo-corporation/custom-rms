from .models.product_template import STORABLE_INVOICE_POLICY


def post_init_hook(env):
    """Pasa a «facturar lo entregado» los almacenables que ya existen, archivados
    incluidos, sin un mensaje de seguimiento por producto."""
    storables = (
        env["product.template"]
        .with_context(active_test=False, tracking_disable=True)
        .search(
            [
                ("is_storable", "=", True),
                ("invoice_policy", "!=", STORABLE_INVOICE_POLICY),
            ]
        )
    )
    storables.write({"invoice_policy": STORABLE_INVOICE_POLICY})
