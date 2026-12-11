from odoo import api, models, _
from odoo.exceptions import UserError
from odoo.tools import html_escape

GROUP_MANAGER = 'rms_unit_composition.group_unit_composition_manager'


class RmsDirectorHelper(models.AbstractModel):
    _name = 'rms.director.helper'
    _description = 'Utilidades de Dirección (comprobación y avisos)'

    @api.model
    def is_manager(self):
        """Dirección real: se mira al usuario, no el modo superusuario del entorno."""
        return self.env.user.has_group(GROUP_MANAGER)

    @api.model
    def check_manager(self, message):
        if not self.is_manager():
            raise UserError(message)

    @api.model
    def request_approval(self, record, summary, text):
        """Crea una actividad «To Do» para cada usuario de Dirección sobre `record`."""
        group = self.env.ref(GROUP_MANAGER).sudo()
        users = group.user_ids.filtered(lambda u: u.active and not u.share)
        if not users:
            raise UserError(_('No hay usuarios en el grupo Dirección a quienes avisar.'))
        note = '<p>%s</p><p><i>%s</i></p>' % (
            html_escape(text or ''), html_escape(_('Solicitado por %s', self.env.user.name)))
        for user in users:
            record.sudo().activity_schedule(
                'mail.mail_activity_data_todo', user_id=user.id, summary=summary, note=note)
        record.message_post(body=_(
            'Se ha solicitado a Dirección: %(summary)s. %(text)s',
            summary=summary, text=text or ''))
        return users
