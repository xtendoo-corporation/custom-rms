from odoo import api, models

GOODS_TYPE = "consu"
DEFAULT_GOODS_INVOICE_POLICY = "delivery"
STANDARD_INVOICE_POLICY = "order"


class ProductTemplate(models.Model):
    _inherit = "product.template"

    @api.model
    def default_get(self, fields):
        """No aplica a ciegas el valor de Ajustes de Ventas al crear.

        Odoo guarda la política de Ajustes como un ``ir.default`` único para todos
        los productos. Si se usara tal cual, los servicios nuevos nacerían con
        «Facturar lo entregado». Se quita del resultado para que la política la
        decida ``_compute_invoice_policy`` según el tipo. Un valor indicado en el
        contexto (``default_invoice_policy``) se sigue respetando.
        """
        defaults = super().default_get(fields)
        if (
            "invoice_policy" in defaults
            and "default_invoice_policy" not in self.env.context
        ):
            del defaults["invoice_policy"]
        return defaults

    @api.depends("type")
    def _compute_invoice_policy(self):
        """Los bienes toman la política de Ajustes de Ventas (por defecto «delivery»).

        Odoo pone «order» en todo bien al recalcular (al crear sin valor o al
        cambiar el tipo). Los demás tipos siguen con el cálculo estándar, salvo
        que hereden «delivery» de cuando eran bien (p. ej. en el formulario, que
        empieza como bien): entonces vuelven a «order», que es lo que habrían
        tenido con el cálculo estándar.
        """
        super()._compute_invoice_policy()
        goods = self.filtered(lambda template: template.type == GOODS_TYPE)
        if goods:
            goods.invoice_policy = self._get_goods_invoice_policy()
        inherited_from_goods = (self - goods).filtered(
            lambda template: template.invoice_policy == DEFAULT_GOODS_INVOICE_POLICY
        )
        inherited_from_goods.invoice_policy = STANDARD_INVOICE_POLICY

    @api.model
    def _get_goods_invoice_policy(self):
        """Política de facturación de los bienes según Ajustes de Ventas."""
        defaults = self.env["ir.default"]._get_model_defaults(self._name)
        return defaults.get("invoice_policy") or DEFAULT_GOODS_INVOICE_POLICY
