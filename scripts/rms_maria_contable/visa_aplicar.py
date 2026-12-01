# #14 VISA contra banco (decisión Jorge 1-dic): NO se crea diario VISA ni cuenta VISA; conciliación bancaria estándar.
# Nada que aplicar. Comprueba el estado actual y sale sin cambios (idempotente).
co = env['res.company'].browse(1)
J = env['account.journal'].sudo()
print('diarios VISA en RMS:', J.search([('company_id', '=', 1), '|', ('code', 'ilike', 'VISA'), ('name', 'ilike', 'visa')]).mapped('code') or 'ninguno (correcto)')
print('CAMBIOS: 0')
env.cr.rollback()
