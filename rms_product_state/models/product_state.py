from odoo import models, fields, api
from odoo.exceptions import ValidationError


class ProductState(models.Model):
    _name = 'product.state'
    _description = 'Estado de Producto'
    _order = 'sequence, id'

    name = fields.Char(string='Nombre', required=True, translate=True)
    code = fields.Char(string='Código', required=True)
    sequence = fields.Integer(string='Secuencia', default=10)
    active = fields.Boolean(string='Activo', default=True)
    default_discount = fields.Float(
        string='Descuento por defecto (%)', digits='Discount',
        help="Descuento que se aplica en la línea de presupuesto a las unidades "
             "en este estado (2ª Mano, Ex-Demo). Sustituye al descuento de la "
             "tarifa del cliente (no se acumulan). Única fuente del porcentaje.",
    )

    _code_unique = models.Constraint(
        'UNIQUE(code)', 'El código del estado debe ser único.',
    )

    @api.constrains('default_discount')
    def _check_default_discount(self):
        for state in self:
            if not 0.0 <= state.default_discount <= 100.0:
                raise ValidationError('El descuento por defecto debe estar entre 0 y 100 %.')
