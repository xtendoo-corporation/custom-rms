from odoo import api, fields, models
from odoo.exceptions import UserError


RETURN_SHIPPING = [
    ('invoice', 'Portes en factura'), ('collect', 'Portes debidos'),
    ('customer', 'Por cuenta del cliente'), ('hand', 'Recoge en mano'),
    ('ours', 'A nuestro cargo'),
]


class RepairOrder(models.Model):
    _inherit = 'repair.order'

    @api.model
    def _rms_default_return_shipping(self):
        value = self.env['ir.config_parameter'].sudo().get_param(
            'rms_repair_sat.default_return_shipping', 'invoice')
        return value if value in dict(RETURN_SHIPPING) else 'invoice'

    rms_return_shipping = fields.Selection(RETURN_SHIPPING, string='Envío de vuelta',
                                            default=_rms_default_return_shipping, required=True)
    rms_return_shipping_effective = fields.Selection(RETURN_SHIPPING, string='Portes de vuelta',
        compute='_compute_rms_return_shipping_effective')
    rms_shipping_line_id = fields.Many2one('sale.order.line', string='Línea de portes', copy=False, readonly=True)
    rms_ready_date = fields.Date(string='Listo desde', copy=False, readonly=True)
    rms_reminder_1_sent = fields.Boolean(string='Primer aviso enviado', copy=False, readonly=True)
    rms_reminder_2_sent = fields.Boolean(string='Segundo aviso enviado', copy=False, readonly=True)
    rms_not_collected = fields.Boolean(string='Sin recoger', copy=False, readonly=True, index=True)

    @api.depends('rms_return_shipping', 'under_warranty')
    def _compute_rms_return_shipping_effective(self):
        for repair in self:
            repair.rms_return_shipping_effective = ('ours' if repair.under_warranty and
                                                     repair.rms_return_shipping == 'invoice'
                                                     else repair.rms_return_shipping)

    def _rms_send_ready_mail(self):
        template = self.env.ref('rms_repair_sat.mail_template_sat_ready')
        recipients = {repair.id: repair.rms_contact_id.email or repair.partner_id.email for repair in self}
        for repair_id, recipient in recipients.items():
            if recipient:
                template.send_mail(repair_id, force_send=False, email_values={'email_to': recipient})

    def _rms_after_stage_change(self, previous):
        changed = self.filtered(lambda repair: previous.get(repair.id) != repair.rms_stage)
        waiting = changed.filtered(lambda repair: repair.rms_stage in ('ready', 'uncollected'))
        ready = waiting.filtered(lambda repair: repair.rms_stage == 'ready')
        if waiting:
            waiting.write({'rms_reminder_1_sent': False, 'rms_reminder_2_sent': False,
                           'rms_not_collected': False})
        if ready:
            ready.write({'rms_ready_date': fields.Date.context_today(ready)})
            ready._rms_send_ready_mail()

    @api.model_create_multi
    def create(self, vals_list):
        repairs = super().create(vals_list)
        repairs.filtered(lambda r: r.rms_stage == 'ready')._rms_after_stage_change({})
        return repairs

    def write(self, vals):
        before = {repair.id: repair.rms_stage for repair in self} if 'rms_stage' in vals or 'state' in vals else {}
        result = super().write(vals)
        if before:
            self._rms_after_stage_change(before)
        if 'under_warranty' in vals or 'rms_return_shipping' in vals:
            for repair in self.filtered(lambda r: r.under_warranty and r.rms_return_shipping == 'invoice'
                                        and r.rms_shipping_line_id and r.rms_shipping_line_id.price_unit):
                repair.rms_shipping_line_id.price_unit = 0.0
        return result

    def action_rms_add_shipping(self):
        self.ensure_one()
        self._rms_check_sat_access('technician')
        if self.rms_return_shipping != 'invoice':
            raise UserError('Elige portes en factura.')
        if self.under_warranty:
            raise UserError('En garantía los portes corren a cargo de RMS.')
        order = self._rms_draft_order()
        product = self.env.ref('rms_repair_sat.product_sat_shipping')
        if not self.rms_shipping_line_id or self.rms_shipping_line_id.order_id != order:
            self.rms_shipping_line_id = self.env['sale.order.line'].create({
                'order_id': order.id, 'product_id': product.id, 'product_uom_qty': 1,
                'name': product.display_name, 'price_unit': 0.0,
            })
        self.rms_shipping_line_id._rms_clear_service_discounts()
        return True

    @api.model
    def _cron_rms_pickup_reminders(self):
        params = self.env['ir.config_parameter'].sudo()
        def days(key, default):
            try:
                return max(0, int(params.get_param('rms_repair_sat.' + key, str(default))))
            except (ValueError, TypeError):
                return default
        n1, n2, n3 = (days('reminder_1_days', 30), days('reminder_2_days', 60),
                      days('reminder_3_days', 90))
        today = fields.Date.context_today(self)
        template = self.env.ref('rms_repair_sat.mail_template_sat_reminder')
        todo = self.env.ref('mail.mail_activity_data_todo')
        group = self.env.ref('rms_repair_sat.group_sat_manager', raise_if_not_found=False)
        users = group.all_user_ids.filtered(lambda user: user.active and not user.share) if group else self.env['res.users']
        users = users or self._rms_admin_users()
        repairs = self.search([('rms_stage', 'in', ('ready', 'uncollected'))])
        recipients = {repair.id: repair.rms_contact_id.email or repair.partner_id.email for repair in repairs}
        activities = self.env['mail.activity'].search([
            ('res_model', '=', 'repair.order'), ('res_id', 'in', repairs.ids),
            ('activity_type_id', '=', todo.id), ('user_id', 'in', users.ids)])
        existing = {(activity.res_id, activity.user_id.id, activity.summary) for activity in activities}
        updates = {}
        for repair in repairs:
            start = (repair.rms_ready_date if repair.rms_stage == 'ready' else repair.rms_rejected_date)
            start = start or fields.Date.to_date(repair.rms_stage_date)
            if not start:
                continue
            elapsed = (today - start).days
            email = recipients[repair.id]
            changes = {}
            if elapsed >= n1 and not repair.rms_reminder_1_sent and email:
                template.send_mail(repair.id, force_send=False, email_values={'email_to': email})
                changes['rms_reminder_1_sent'] = True
            if elapsed >= n2 and not repair.rms_reminder_2_sent and email:
                template.send_mail(repair.id, force_send=False, email_values={'email_to': email})
                changes['rms_reminder_2_sent'] = True
            if elapsed >= n3 and not repair.rms_not_collected:
                summary = 'Equipo sin recoger %s' % repair.name
                for user in users:
                    key = (repair.id, user.id, summary)
                    if key not in existing:
                        repair.activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                                                 date_deadline=today, summary=summary)
                        existing.add(key)
                changes['rms_not_collected'] = True
            if changes:
                key = tuple(sorted(changes.items()))
                updates.setdefault(key, self.browse())
                updates[key] |= repair
        for items, records in updates.items():
            records.write(dict(items))
        return True


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_sat_default_return_shipping = fields.Selection(RETURN_SHIPPING, string='Envío de vuelta por defecto',
        config_parameter='rms_repair_sat.default_return_shipping', default='invoice')
    rms_sat_reminder_1_days = fields.Integer(string='Primer aviso (días)',
        config_parameter='rms_repair_sat.reminder_1_days', default=30)
    rms_sat_reminder_2_days = fields.Integer(string='Segundo aviso (días)',
        config_parameter='rms_repair_sat.reminder_2_days', default=60)
    rms_sat_reminder_3_days = fields.Integer(string='Sin recoger (días)',
        config_parameter='rms_repair_sat.reminder_3_days', default=90)
