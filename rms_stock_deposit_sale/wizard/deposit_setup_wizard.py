from odoo import _, api, fields, models
from odoo.exceptions import UserError


class RmsDepositSetupWizard(models.TransientModel):
    _name = 'rms.deposit.setup.wizard'
    _description = 'Alta de depósito de cliente'

    partner_id = fields.Many2one('res.partner', string='Cliente', required=True,
                                 domain="[('parent_id', '=', False)]")
    company_id = fields.Many2one('res.company', string='Sociedad', required=True,
                                 default=lambda self: self.env.company)
    warehouse_id = fields.Many2one('stock.warehouse', string='Almacén',
                                   compute='_compute_warehouse', store=True, readonly=False,
                                   domain="[('company_id', '=', company_id)]")
    location_id = fields.Many2one('stock.location', string='Ubicación del cliente', readonly=True)
    route_id = fields.Many2one('stock.route', string='Ruta', readonly=True)
    state = fields.Selection([('draft', 'Datos'), ('done', 'Hecho')], default='draft')
    result = fields.Html(string='Resultado', readonly=True)

    @api.depends('company_id')
    def _compute_warehouse(self):
        for wizard in self:
            wizard.warehouse_id = self.env['stock.warehouse']._rms_deposit_warehouse(wizard.company_id)

    def action_setup(self):
        """Ubicación hija + ruta + regla pull del cliente, en la sociedad elegida. Idempotente."""
        self.ensure_one()
        if not self.warehouse_id or self.warehouse_id.company_id != self.company_id:
            raise UserError(_("El almacén no es de la sociedad elegida."))
        loc, route, created = self.env['res.partner']._rms_deposit_setup_partner(
            self.partner_id, self.company_id, self.warehouse_id)
        self.write({
            'location_id': loc.id, 'route_id': route.id, 'state': 'done',
            'result': _("<p>Depósito de <b>%(partner)s</b> en <b>%(company)s</b>: ubicación <b>%(loc)s</b> y "
                        "ruta <b>%(route)s</b>.</p><p>%(msg)s</p>",
                        partner=self.partner_id.name, company=self.company_id.name, loc=loc.complete_name,
                        route=route.name,
                        msg=_("Creado ahora.") if created else _("Ya existía: no se ha cambiado nada.")),
        })
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new'}

    def action_open_route(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.route', 'res_id': self.route_id.id,
                'view_mode': 'form'}


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def action_rms_deposit_setup(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _("Alta de depósito de cliente"),
                'res_model': 'rms.deposit.setup.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_partner_id': self.commercial_partner_id.id}}

    @api.model
    def _rms_deposit_setup_partner(self, partner, company, warehouse):
        """Crea (o recoge) ubicación + ruta + regla pull para `partner` en `company`.
        Devuelve (ubicación, ruta, creado_ahora)."""
        Location = self.env['stock.location'].sudo().with_company(company)
        Route = self.env['stock.route'].sudo().with_company(company)
        Rule = self.env['stock.rule'].sudo().with_company(company)
        partner = partner.commercial_partner_id
        types = warehouse.sudo()._rms_deposit_setup()
        root = self.env['stock.cession']._rms_deposit_location(company)
        created = False
        route = Route.search([('rms_deposit', '=', True), ('rms_deposit_partner_id', '=', partner.id),
                              ('company_id', '=', company.id)], limit=1)
        loc = route.rms_deposit_location_id or Location.search([
            ('location_id', '=', root.id), ('name', '=', partner.name), ('company_id', '=', company.id)], limit=1)
        if not loc:
            loc = Location.create({'name': partner.name, 'location_id': root.id, 'usage': 'transit',
                                   'company_id': company.id})
            created = True
        if not route:
            route = Route.create({
                'name': _("Depósito %s", partner.name), 'sale_selectable': True, 'product_selectable': False,
                'company_id': company.id, 'rms_deposit': True, 'rms_deposit_partner_id': partner.id,
                'rms_deposit_location_id': loc.id})
            created = True
        if not route.rule_ids:
            Rule.create({
                'name': _("Venta desde %s", loc.complete_name), 'route_id': route.id, 'action': 'pull',
                'picking_type_id': types['sale'].id, 'location_src_id': loc.id,
                'location_dest_id': self.env.ref('stock.stock_location_customers').id,
                'procure_method': 'make_to_stock', 'company_id': company.id,
                'warehouse_id': warehouse.id})
            created = True
        return loc, route, created
