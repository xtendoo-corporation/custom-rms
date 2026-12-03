from lxml import etree

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import str2bool

from odoo.addons.rms_sale_unit_state.models.feature_flags import _rms_feature_enabled


PARAM = 'rms_unit_state_board.add_to_quote'


def _add_to_quote_enabled(env):
    # La configuración no es legible por el comercial; solo se expone el booleano.
    raw = env['ir.config_parameter'].sudo().get_param(PARAM, 'False')
    try:
        return str2bool(raw, default=False)
    except (ValueError, TypeError, AttributeError):
        return False


class UnitStateBoard(models.Model):
    _inherit = 'rms.unit.state.board'

    can_add_to_quote = fields.Boolean(compute='_compute_can_add_to_quote')

    @api.depends('lot_id', 'source', 'situation', 'board_state')
    def _compute_can_add_to_quote(self):
        enabled = _add_to_quote_enabled(self.env)
        discontinued = _rms_feature_enabled(self.env, 'sell_discontinued') if enabled else False
        for row in self:
            row.can_add_to_quote = bool(
                enabled and row.lot_id and row.source == 'stock' and row.situation == 'free'
                and (row.board_state in ('ex_demo', 'second_hand')
                     or (row.board_state == 'discontinued' and discontinued))
            )

    @api.model
    def get_view(self, view_id=None, view_type='form', **options):
        result = super().get_view(view_id=view_id, view_type=view_type, **options)
        if (view_type != 'list' or not _add_to_quote_enabled(self.env)
                or not self.env.user.has_group('sales_team.group_sale_salesman')):
            return result
        result = dict(result)
        arch = etree.fromstring(result['arch'])
        if arch.tag == 'list':
            etree.SubElement(arch, 'field', name='can_add_to_quote', column_invisible='True')
            etree.SubElement(arch, 'button', name='action_add_to_quote', type='object',
                             string='Añadir a presupuesto', invisible='not can_add_to_quote')
            result['arch'] = etree.tostring(arch, encoding='unicode')
        return result

    def action_add_to_quote(self):
        self.ensure_one()
        self.check_access('read')
        if not self.can_add_to_quote:
            raise UserError('Esta caja ya no está disponible para añadirla a un presupuesto.')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Añadir a presupuesto',
            'res_model': 'rms.unit.board.add.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_board_id': self.id},
        }


class UnitBoardAddWizard(models.TransientModel):
    _name = 'rms.unit.board.add.wizard'
    _description = 'Añadir caja a presupuesto'

    board_id = fields.Many2one('rms.unit.state.board', required=True, readonly=True)
    product_id = fields.Many2one(related='board_id.product_id', readonly=True)
    serial = fields.Char(related='board_id.serial', readonly=True)
    board_state = fields.Selection(related='board_id.board_state', readonly=True)
    unit_price = fields.Monetary(related='board_id.unit_price', currency_field='currency_id', readonly=True)
    currency_id = fields.Many2one(related='board_id.currency_id', readonly=True)
    company_id = fields.Many2one(related='board_id.company_id', readonly=True)
    destination = fields.Selection([
        ('existing', 'Presupuesto existente'), ('new', 'Presupuesto nuevo'),
    ], required=True, default='existing', string='Destino')
    order_id = fields.Many2one('sale.order', string='Presupuesto',
        domain="[('state', 'in', ('draft', 'sent')), ('company_id', '=', company_id)]")
    partner_id = fields.Many2one('res.partner', string='Cliente')

    def action_confirm(self):
        self.ensure_one()
        row = self.board_id
        row.check_access('read')
        if (self.env.user.has_group('sales_team.group_sale_salesman')
                and not self.env['stock.lot'].has_access('read')
                and not _rms_feature_enabled(self.env, 'salesperson_boxes')):
            raise UserError('Activa "Los comerciales pueden elegir cajas" en Ajustes → Ventas')
        with self.env.cr.savepoint():
            # La vista SQL no recibe invalidaciones automáticas al cambiar reservas.
            self.env.flush_all()
            row.invalidate_recordset()
            if not row.exists() or not row.lot_id:
                raise UserError('Esta caja ya no está disponible para añadirla a un presupuesto.')
            # Serializa la reserva incluso cuando el otro pedido pertenece a otro comercial.
            lot_id = row.lot_id.id
            self.env.cr.execute(
                'SELECT id FROM stock_lot WHERE id = ANY(%s) ORDER BY id FOR UPDATE',
                ([lot_id],),
            )
            if not self.env.cr.fetchone():
                raise UserError('Esta caja ya no está disponible para añadirla a un presupuesto.')
            self.env.cr.execute("""
                SELECT 1 FROM sale_order_line_serial serial
                JOIN sale_order_line line ON line.id = serial.sale_order_line_id
                JOIN sale_order sale ON sale.id = line.order_id
                WHERE serial.lot_id = %s AND sale.state != 'cancel'
                LIMIT 1
            """, (lot_id,))
            if self.env.cr.fetchone():
                raise UserError('Esta caja ya no está disponible para añadirla a un presupuesto.')
            row.invalidate_recordset()
            if not row.can_add_to_quote:
                raise UserError('Esta caja ya no está disponible para añadirla a un presupuesto.')
            if self.destination == 'existing':
                order = self.order_id
                if not order:
                    raise UserError('Selecciona un presupuesto existente.')
                order.check_access('write')
                if order.state not in ('draft', 'sent') or order.company_id != row.company_id:
                    raise UserError('Selecciona un presupuesto en borrador o enviado de la misma empresa.')
            elif self.destination == 'new':
                if not self.partner_id:
                    raise UserError('Selecciona un cliente para el presupuesto nuevo.')
                order = self.env['sale.order'].create({
                    'partner_id': self.partner_id.id, 'company_id': row.company_id.id,
                })
            else:
                raise UserError('Selecciona el destino de la caja.')
            line = self.env['sale.order.line'].create({
                'order_id': order.id, 'product_id': row.product_id.id, 'product_uom_qty': 1,
            })
            self.env['sale.order.line.serial'].create({
                'sale_order_line_id': line.id, 'lot_id': row.lot_id.id,
            })
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order',
                'view_mode': 'form', 'res_id': order.id, 'target': 'current'}


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_add_to_quote = fields.Boolean(string='Añadir cajas a presupuesto desde Equipos por estado',
                                      config_parameter=PARAM)
