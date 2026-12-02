from odoo.addons.rms_sii_defaults.hooks import post_init_hook
post_init_hook(env)
env.cr.commit()
print('hook ok')
