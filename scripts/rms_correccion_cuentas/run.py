#!/usr/bin/python3 -I
"""Ejecuta un script en `odoo shell` local o en prod (SSH). Uso:
    run.py local|prod script.py [VAR=valor ...]  [--snap RUTA.json]
Inyecta las VAR como os.environ y el CSV de proveedores como CSV_B64. Con --snap guarda lo impreso entre
@@SNAP@@ y @@ENDSNAP@@ (snapshot previo) y @@CREATED@@..@@ENDCREATED@@ (registros creados). Nunca imprime secretos."""
import base64, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
target, script = args[0], args[1]
rest = args[2:]
snap = None
inp = None
if '--input' in rest:
    i = rest.index('--input'); inp = rest[i + 1]; del rest[i:i + 2]
if '--snap' in rest:
    i = rest.index('--snap'); snap = rest[i + 1]; del rest[i:i + 2]
env_vars = dict(kv.split('=', 1) for kv in rest)
env_vars['CSV_B64'] = base64.b64encode(open(os.path.join(HERE, 'proveedores_410_400.csv'), 'rb').read()).decode()
if inp:
    env_vars['INPUT_B64'] = base64.b64encode(open(os.path.expanduser(inp), 'rb').read()).decode()
    if os.path.exists(os.path.expanduser(inp) + '.created.json'):
        env_vars['CREATED_B64'] = base64.b64encode(open(os.path.expanduser(inp) + '.created.json', 'rb').read()).decode()
pre = 'import os\nfor _k,_v in %r.items(): os.environ[_k]=_v\n' % env_vars
code = pre + open(script, encoding='utf-8').read()
if target == 'local':
    cmd = ['docker', 'exec', '-i', 'odoo_19-odoo-1', 'odoo', 'shell', '--no-http', '-d',
           os.environ.get('DB', 'rms_ensayo_maria_20261202'), '--log-level=error']
    e = os.environ.copy()
else:
    cfg = {}
    for ln in open(os.path.expanduser('~/skills/clients/rms/access.env')):
        if '=' in ln and not ln.startswith('#'):
            k, v = ln.split('=', 1); cfg[k.strip()] = v.strip().strip('"').strip("'")
    e = os.environ.copy(); e['SSHPASS'] = cfg['SSH_PASSWORD']
    cmd = ['sshpass', '-e', 'ssh', '-o', 'StrictHostKeyChecking=accept-new', '-p', cfg['SSH_PORT'],
           '%s@%s' % (cfg['SSH_USER'], cfg['SSH_HOST']),
           'docker exec -i rms-odoo-1 odoo shell --no-http -d rms-contabilidad --log-level=error']
r = subprocess.run(cmd, input=code, capture_output=True, text=True, env=e, timeout=1800)
txt = r.stdout
if snap:
    for tag, suf in (('SNAP', ''), ('CREATED', '.created.json')):
        m = re.search(r'@@%s@@(.*?)@@END%s@@' % (tag, tag), txt, re.S)
        if m:
            open(snap + suf, 'w').write(m.group(1))
            os.chmod(snap + suf, 0o600)
    txt = re.sub(r'@@(SNAP|CREATED)@@.*?@@END\1@@', r'[\1 guardado]', txt, flags=re.S)
keep = [l for l in txt.splitlines() if not re.match(r'^(  File|    |Traceback|\s*$)', l) and 'WARNING' not in l and 'DeprecationWarning' not in l]
print('\n'.join(keep))
if r.returncode:
    print('rc', r.returncode, (r.stderr or '')[-300:].replace(os.environ.get('HOME', '~'), '~'))
