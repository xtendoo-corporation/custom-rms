#!/usr/bin/python3 -I
"""run.py <local|prod> <script.py> [args...]: ejecuta un script en `odoo shell` (local: copia ensayo; prod: rms-contabilidad por SSH).
Variable ARGS (JSON) disponible en el script como `ARGS`. Credenciales del .env, nunca se imprimen."""
import os, subprocess, sys
ENV = os.path.expanduser("~/skills/clients/rms/access.env")
LOCAL_DB = os.environ.get("RMS_LOCAL_DB", "rms_ensayo_maria_20261202")
def cargar():
    d = {}
    for ln in open(ENV, encoding="utf-8"):
        ln = ln.strip()
        if ln and not ln.startswith("#") and "=" in ln:
            k, v = ln.split("=", 1); d[k.strip()] = v.strip().strip('"').strip("'")
    return d
where, script = sys.argv[1], sys.argv[2]
pre = "ARGS = %r\n" % (sys.argv[3:],)
code = pre + open(script, encoding="utf-8").read()
if where == "local":
    cmd = ["docker", "exec", "-i", "odoo_19-odoo-1", "odoo", "shell", "--no-http", "-d", LOCAL_DB, "--log-level=error"]
    env = os.environ.copy()
else:
    e = cargar(); env = os.environ.copy(); env["SSHPASS"] = e["SSH_PASSWORD"]
    cmd = ["sshpass", "-e", "ssh", "-o", "StrictHostKeyChecking=accept-new", "-p", e["SSH_PORT"], "%s@%s" % (e["SSH_USER"], e["SSH_HOST"]),
           "docker exec -i rms-odoo-1 odoo shell --no-http -d rms-contabilidad --log-level=error"]
r = subprocess.run(cmd, input=code, capture_output=True, text=True, env=env, timeout=900)
sys.stdout.write(r.stdout)
sys.stderr.write("\n".join(l for l in r.stderr.splitlines() if "WARNING" not in l and "DeprecationWarning" not in l)[-1500:])
