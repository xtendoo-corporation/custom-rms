INVOICE_POLICY_DELIVERY = "delivery"
INVOICE_POLICY_ORDER = "order"


def post_init_hook(env):
    """Deja en Ajustes de Ventas «Facturar lo entregado» como política de los bienes.

    No toca los productos existentes: eso lo hace el script puntual
    ``scripts/rms_politica_facturacion``.
    """
    env["ir.default"].set("product.template", "invoice_policy", INVOICE_POLICY_DELIVERY)


def uninstall_hook(env):
    """Devuelve Ajustes de Ventas al valor estándar de Odoo."""
    env["ir.default"].set("product.template", "invoice_policy", INVOICE_POLICY_ORDER)
