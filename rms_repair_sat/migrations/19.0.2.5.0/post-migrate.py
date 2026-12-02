from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Activity = env['mail.activity'].sudo()
    todo = env.ref('mail.mail_activity_data_todo')
    for key, prefix in [('payment', 'Cobrar la reparación '), ('invoice', 'Facturar la reparación ')]:
        kind = env.ref('rms_repair_sat.activity_type_sat_' + key)
        activities = Activity.search([('res_model', '=', 'repair.order'), ('activity_type_id', '=', todo.id),
                                      ('summary', '=like', prefix + '%')])
        if activities:
            activities.write({'activity_type_id': kind.id})
