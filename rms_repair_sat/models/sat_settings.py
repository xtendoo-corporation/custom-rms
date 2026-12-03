import json

from odoo import api, fields, models, Command
from odoo.exceptions import AccessError

from .sat_notifications import RETURN_SHIPPING


class SatSettings(models.TransientModel):
    _name = 'rms.sat.settings'
    _description = 'Ajustes del SAT'

    reminder_1_days = fields.Integer(string='Primer aviso (días)', default=30)
    reminder_2_days = fields.Integer(string='Segundo aviso (días)', default=60)
    reminder_3_days = fields.Integer(string='Sin recoger (días)', default=90)
    default_return_shipping = fields.Selection(RETURN_SHIPPING, string='Envío de vuelta por defecto', default='invoice')
    parts_discount = fields.Float(string='Descuento de piezas nuevas (%)', default=30)
    used_extra_discount = fields.Float(string='Descuento adicional de piezas de 2ª mano (%)', default=50)
    default_warranty_months = fields.Integer(string='Garantía por defecto (meses)', default=24)
    spare_return_days = fields.Integer(string='Plazo de devolución del repuesto (días)', default=30)
    receipt_terms = fields.Html(string='Condiciones del resguardo')
    admin_user_ids = fields.Many2many('res.users', string='Avisos de Administración para')

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        params = self.env['ir.config_parameter'].sudo()
        for name in fields_list:
            if name not in self._fields or name in ('admin_user_ids', 'id', 'display_name'):
                continue
            raw = params.get_param('rms_repair_sat.' + name)
            if raw is not False and raw is not None:
                field = self._fields[name]
                try:
                    values[name] = int(raw) if field.type == 'integer' else float(raw) if field.type == 'float' else raw
                except (ValueError, TypeError):
                    continue
        if 'admin_user_ids' in fields_list:
            try:
                ids = json.loads(params.get_param('rms_repair_sat.admin_user_ids', '[]'))
                values['admin_user_ids'] = [Command.set(ids if isinstance(ids, list) else [])]
            except (ValueError, TypeError):
                pass
        return values

    def action_save(self):
        self.ensure_one()
        if not self.env.user.has_group('rms_repair_sat.group_sat_manager'):
            raise AccessError('Solo el responsable del SAT puede cambiar estos ajustes.')
        params = self.env['ir.config_parameter'].sudo()
        for name in ('reminder_1_days', 'reminder_2_days', 'reminder_3_days', 'default_return_shipping',
                     'parts_discount', 'used_extra_discount', 'default_warranty_months', 'spare_return_days', 'receipt_terms'):
            params.set_param('rms_repair_sat.' + name, self[name] if self[name] is not False else '')
        params.set_param('rms_repair_sat.admin_user_ids', json.dumps(self.admin_user_ids.ids))
        return {'type': 'ir.actions.act_window_close'}
