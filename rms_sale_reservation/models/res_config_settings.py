from odoo import fields, models

PARAM_DEFAULT_DAYS = 'rms_sale_reservation.default_days'
PARAM_MAX_DAYS = 'rms_sale_reservation.max_days'
PARAM_GRACE_HOURS = 'rms_sale_reservation.grace_hours'


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_reservation_default_days = fields.Integer(
        string='Reserva: días laborables por defecto', config_parameter=PARAM_DEFAULT_DAYS, default=1,
        help='24 h laborables = 1 día laborable: misma hora del siguiente día laborable.')
    rms_reservation_max_days = fields.Integer(
        string='Reserva: máximo del comercial (días laborables)', config_parameter=PARAM_MAX_DAYS, default=5,
        help='Contados desde el inicio de la reserva. Por encima solo un administrador de ventas.')
    rms_reservation_grace_hours = fields.Integer(
        string='Reserva: gracia (horas laborables)', config_parameter=PARAM_GRACE_HOURS, default=2,
        help='Tras caducar, el comercial tiene este tiempo para ampliarla antes de que se liberen las unidades.')
