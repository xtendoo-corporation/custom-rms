# D · cabecera común (se antepone a cada script con run_d.sh). Se ejecuta con `odoo shell -d BD`.
# Sin APPLY=1 simula (rollback). Idempotente: xmlid sage_mig.d_*. Nunca borra. Nunca envía correo ni llama a la AEAT.
import os, re, json, unicodedata
APPLY = os.environ.get('APPLY') == '1'
IN_DIR = os.environ.get('D_IN', '/tmp/d_in')
MOD = 'sage_mig'
IMD = env['ir.model.data']
env = env(context=dict(env.context, tracking_disable=True, mail_notrack=True, mail_create_nolog=True,
                       mail_create_nosubscribe=True, no_reset_password=True, mail_auto_subscribe_no_notify=True))
IMD = env['ir.model.data']
def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9 ]', '', s).strip()
def xid_get(name, model):
    rid = IMD._xmlid_to_res_id('%s.%s' % (MOD, name), raise_if_not_found=False)
    return env[model].browse(rid).exists() if rid else env[model]
def xid_set(name, rec):
    if not IMD.search_count([('module', '=', MOD), ('name', '=', name)]):
        IMD.create({'module': MOD, 'name': name, 'model': rec._name, 'res_id': rec.id, 'noupdate': True})
def sheet(fname):
    import openpyxl
    return openpyxl.load_workbook(os.path.join(IN_DIR, fname), data_only=True).worksheets[0]
rep = {'apply': APPLY}
def finish():
    if APPLY:
        env.cr.commit()
    else:
        env.cr.rollback()
    print('REPORT_JSON=' + json.dumps(rep, ensure_ascii=False, default=str))
