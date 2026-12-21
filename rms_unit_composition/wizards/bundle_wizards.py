from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class RmsUnitBundleAddOrderWizard(models.TransientModel):
    _name = 'rms.unit.bundle.add.order.wizard'
    _description = 'Añadir un paquete a un presupuesto'

    bundle_id = fields.Many2one('rms.unit.bundle', string='Paquete', required=True, readonly=True)
    partner_id = fields.Many2one('res.partner', string='Cliente')
    order_id = fields.Many2one(
        'sale.order', string='Presupuesto existente',
        domain="[('state', 'in', ('draft', 'sent')), ('partner_id', '=?', partner_id)]",
        help='Déjalo vacío para crear un presupuesto nuevo para el cliente.')

    def action_confirm(self):
        self.ensure_one()
        bundle = self.bundle_id
        # «El primero bloquea»: si dos comerciales pulsan a la vez, el segundo
        # espera a que termine el primero y después ve el paquete ya cogido.
        self.env.cr.execute('SELECT id FROM rms_unit_bundle WHERE id = %s FOR UPDATE', (bundle.id,))
        bundle.invalidate_recordset()
        if bundle.sale_order_id and bundle.sale_order_id.state != 'cancel':
            raise UserError(_(
                'Este paquete ya está en el presupuesto %(order)s (comercial %(user)s).',
                order=bundle.sale_order_id.name, user=bundle.sale_user_id.name or _('sin asignar')))
        if bundle.state != 'approved':
            raise UserError(_('Solo se puede añadir a un presupuesto un paquete «Aprobado por Dirección».'))
        # La unidad manda: si otra reserva o venta tiene alguna caja, no se añade. El UPDATE sin cambios
        # crea versión nueva de las filas: si otro presupuesto coge a la vez una de estas cajas (otro paquete
        # que la comparte), una de las dos transacciones falla por concurrencia y Odoo la reintenta, ya
        # viendo la caja cogida.
        lots = bundle.line_ids.lot_id
        if lots:
            self.env.cr.execute('UPDATE stock_lot SET write_date = write_date WHERE id IN %s', (tuple(lots.ids),))
        bundle.invalidate_recordset(['availability', 'blocked_reason'])
        if bundle.blocked_reason:
            raise UserError(_(
                'El paquete «%(bundle)s» no está disponible: %(reason)s.',
                bundle=bundle.name, reason=bundle.blocked_reason))
        if bundle.allocation_mismatch:
            raise UserError(_(
                'El reparto interno (%(alloc)s) no coincide con el precio total (%(total)s). '
                'Pide a Dirección que lo corrija antes de presupuestar.',
                alloc=bundle.currency_id.format(bundle.allocated_total),
                total=bundle.currency_id.format(bundle.price_total)))
        order = self.order_id
        if not order:
            if not self.partner_id:
                raise UserError(_('Elige un presupuesto existente o un cliente para crear uno nuevo.'))
            order = self.env['sale.order'].create({'partner_id': self.partner_id.id})
        if order.state not in ('draft', 'sent'):
            raise UserError(_('El presupuesto %s ya no está en borrador/enviado.', order.name))

        try:
            created = self._create_order_lines(order, bundle)
        except ValidationError as error:
            raise UserError(_(
                'No se puede añadir el paquete «%(bundle)s» al presupuesto: %(error)s',
                bundle=bundle.name, error=error.args[0] if error.args else str(error))) from error

        total = sum(
            l.price_unit * l.product_uom_qty * (1 - (l.discount or 0.0) / 100.0)
            for l in created.filtered(lambda l: not l.display_type))
        if bundle.currency_id.compare_amounts(total, bundle.price_total):
            raise UserError(_(
                'El total de las líneas (%(total)s) no coincide con el precio del paquete (%(price)s). '
                'No se ha añadido nada.',
                total=bundle.currency_id.format(total), price=bundle.currency_id.format(bundle.price_total)))

        bundle.write({'state': 'reserved', 'sale_order_id': order.id})
        bundle.message_post(body=_('Paquete añadido al presupuesto %s.', order.name))
        order.message_post(body=_('Añadido el paquete de 2ª mano «%s».', bundle.name))
        return order.get_formview_action()

    def _create_order_lines(self, order, bundle):
        Line = self.env['sale.order.line']
        # Contexto de paquete (rms_product_state): la 2ª Mano entra aunque no se venda suelta y no se
        # exige precio en la caja, porque el precio lo pone el reparto del paquete.
        Serial = self.env['sale.order.line.serial'].sudo().with_context(rms_second_hand_from_pack=True)
        sequence = max(order.order_line.mapped('sequence') or [0]) + 1
        created = Line.create({
            'order_id': order.id,
            'display_type': 'line_section',
            'name': bundle.name,
            'sequence': sequence,
            'collapse_prices': not bundle.show_piece_prices,
            'rms_bundle_id': bundle.id,
        })
        for bline in bundle.line_ids:
            sequence += 1
            line = Line.create({
                'order_id': order.id,
                'product_id': bline.product_id.id,
                'product_uom_qty': bline.quantity,
                'price_unit': bline.internal_price,
                'sequence': sequence,
                'rms_bundle_id': bundle.id,
            })
            if bline.lot_id:
                # Con sudo: el módulo base bloquea el precio a los comerciales y aquí el
                # precio es el reparto interno acordado por Dirección.
                Serial.create({
                    'sale_order_line_id': line.id,
                    'lot_id': bline.lot_id.id,
                    'price_unit': bline.internal_price,
                })
                # El estado 2ª Mano aplica un 10 % automático; el paquete tiene precio cerrado.
                vals = {'discount': 0.0}
                vals.update({f: 0.0 for f in ('discount1', 'discount2', 'discount3') if f in line._fields})
                line.sudo().write(vals)
            created |= line
        return created


class RmsUnitBundleProposeWizard(models.TransientModel):
    _name = 'rms.unit.bundle.propose.wizard'
    _description = 'Proponer un cambio de paquete a Dirección'

    bundle_id = fields.Many2one('rms.unit.bundle', string='Paquete', required=True, readonly=True)
    currency_id = fields.Many2one(related='bundle_id.currency_id')
    text = fields.Text(string='Cambio propuesto', required=True)
    proposed_price = fields.Monetary(string='Precio propuesto', currency_field='currency_id')

    def action_confirm(self):
        self.ensure_one()
        text = self.text
        if self.proposed_price:
            text += _(' Precio propuesto: %s.', self.currency_id.format(self.proposed_price))
        self.env['rms.director.helper'].request_approval(
            self.bundle_id, _('Cambio propuesto en el paquete'), text)
        return {'type': 'ir.actions.act_window_close'}
