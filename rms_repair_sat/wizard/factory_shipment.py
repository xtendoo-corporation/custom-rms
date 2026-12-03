from odoo import api, fields, models, _
from odoo.exceptions import UserError


class FactoryShipmentAddWizard(models.TransientModel):
    _name = 'rms.factory.shipment.add.wizard'
    _description = 'Añadir reparaciones a envío a fábrica'

    shipment_id = fields.Many2one('rms.factory.shipment', string='Envío', required=True, domain="[('state', '=', 'draft')]")
    repair_ids = fields.Many2many('repair.order', string='Reparaciones', domain="[('id', 'in', available_repair_ids)]")
    available_repair_ids = fields.Many2many('repair.order', 'rms_factory_shipment_wizard_available_rel', 'wizard_id', 'repair_id', compute='_compute_available_repairs')

    @api.depends('shipment_id', 'shipment_id.factory_partner_id')
    def _compute_available_repairs(self):
        for wizard in self:
            if not wizard.shipment_id:
                wizard.available_repair_ids = False
                continue
            candidates = self.env['repair.order'].search([
                ('rms_in_sat', '=', True), ('rms_stage', 'not in', ['factory', 'delivered', 'cancel']),
                ('rms_factory_shipment_id', '=', False),
                '|', ('rms_factory_partner_id', '=', False), ('rms_factory_partner_id', '=', wizard.shipment_id.factory_partner_id.id)])
            wizard.available_repair_ids = candidates.filtered(lambda r: not r.rms_physically_at_factory and r._rms_is_in_sat_or_ra())

    def action_confirm(self):
        self.ensure_one()
        if self.shipment_id.state != 'draft':
            raise UserError(_('Solo se pueden añadir reparaciones a un envío en borrador.'))
        if not self.repair_ids:
            raise UserError(_('Selecciona alguna reparación.'))
        self.repair_ids._rms_validate_shipment_candidates(self.shipment_id)
        self.repair_ids.write({'rms_factory_shipment_id': self.shipment_id.id})
        return {'type': 'ir.actions.act_window_close'}
