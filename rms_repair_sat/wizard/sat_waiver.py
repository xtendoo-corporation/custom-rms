from odoo import fields, models
from odoo.exceptions import UserError


class SatWaiverWizard(models.TransientModel):
    _name = 'rms.sat.waiver.wizard'
    _description = 'Pedir perdonar un cargo'

    res_model = fields.Selection([('repair.order', 'Reparación'), ('rms.warranty.spare', 'Repuesto')], required=True)
    res_id = fields.Integer(required=True)
    reason = fields.Text(string='Motivo', required=True)

    def action_confirm(self):
        self.ensure_one()
        record = self.env[self.res_model].browse(self.res_id).exists()
        if not record:
            raise UserError('El documento ya no existe.')
        record._rms_request_waiver(self.reason)
        return {'type': 'ir.actions.act_window_close'}
