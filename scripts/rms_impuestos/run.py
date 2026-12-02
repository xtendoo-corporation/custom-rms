#!/usr/bin/python3 -I
"""Ejecuta un script en `odoo shell` SOLO LOCAL (contenedor odoo_19-odoo-1). Uso: DB=rms_imp_20261202 run.py script.py [VAR=valor ...]
Sin soporte de prod a propósito (producción congelada)."""
import os, subprocess, sys
a = sys.argv[1:]
script, env_vars = a[0], dict(kv.split('=', 1) for kv in a[1:])
pre = 'import os\nfor _k,_v in %r.items(): os.environ[_k]=_v\n' % env_vars
code = pre + open(script, encoding='utf-8').read()
db = os.environ.get('DB', 'rms_imp_20261202')
r = subprocess.run(['docker', 'exec', '-i', 'odoo_19-odoo-1', 'odoo', 'shell', '--no-http', '-d', db, '--log-level=error', '--addons-path=/tmp/imp_addons,/opt/odoo/custom/src/odoo/addons,/opt/odoo/custom/src/odoo/odoo/addons'],
                   input=code, capture_output=True, text=True, timeout=3000)
print('\n'.join(l for l in r.stdout.splitlines() if 'WARNING' not in l and 'DeprecationWarning' not in l))
if r.returncode:
    print('rc', r.returncode, r.stderr[-1500:])
