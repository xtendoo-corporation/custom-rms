# -*- coding: utf-8 -*-

from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    rms_label_name = fields.Char(
        string="Nombre en etiqueta",
        help="Si se rellena, se imprime tal cual en la etiqueta.",
    )
