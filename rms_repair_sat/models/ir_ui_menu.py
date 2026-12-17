# -*- coding: utf-8 -*-
from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def _rms_sat_rename_root(self):
        """Llama «SAT» al menú estándar de Reparaciones en todos los idiomas activos."""
        menu = self.env.ref('repair.menu_repair_order', raise_if_not_found=False)
        if menu:
            langs = [code for code, _name in self.env['res.lang'].get_installed()]
            menu.update_field_translations('name', {lang: 'SAT' for lang in langs})
