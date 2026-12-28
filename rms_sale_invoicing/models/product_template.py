from odoo import api, models

STORABLE_INVOICE_POLICY = "delivery"


class ProductTemplate(models.Model):
    _inherit = "product.template"

    @api.model
    def default_get(self, fields):
        """Ignora la política guardada en Ajustes de Ventas.

        Odoo la guarda como un único valor por defecto para todos los productos;
        si se aplicara, el cálculo por tipo no llegaría a ejecutarse al crear. Un
        valor indicado en el contexto (``default_invoice_policy``) se respeta.
        """
        defaults = super().default_get(fields)
        if "default_invoice_policy" not in self.env.context:
            defaults.pop("invoice_policy", None)
        return defaults

    @api.depends("type", "is_storable")
    def _compute_invoice_policy(self):
        """Los almacenables se facturan por lo entregado; el resto, como Odoo."""
        super()._compute_invoice_policy()
        self.filtered("is_storable").invoice_policy = STORABLE_INVOICE_POLICY
