from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    rms_component_label = fields.Char(
        string='Nombre corto en la composición',
        help='Se usa en el resumen de composición de una unidad (p. ej. «FC», «Waves»). '
             'Si está vacío se usa la referencia interna o el nombre.',
    )
