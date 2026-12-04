#!/usr/bin/env bash
# go.sh <local|prod> <dry|apply|verify>  -> imprime resumen; guarda JSON completo en ~/backups/rms/ (snapshot previo)
set -e
d=$(dirname "$0"); out=$(mktemp)
"$d/run.py" "$1" "$d/aplicar.py" "$2" > "$out" 2>/dev/null || true
python3 -I - "$out" "$1" "$2" <<'PY'
import sys,re,json,os,datetime
t=open(sys.argv[1]).read(); m=re.search(r'@@JSON@@(.*?)@@END@@',t,re.S)
if not m: print('SIN RESULTADO'); print(t[-800:]); sys.exit(1)
r=json.loads(m.group(1))
if 'errors' in r: print('ERRORES',r['errors']); sys.exit(2)
if sys.argv[2]=='prod' and sys.argv[3]!='verify':
    os.makedirs(os.path.expanduser('~/backups/rms'),exist_ok=True)
    f=os.path.expanduser('~/backups/rms/amortizaciones_%s_%s.json'%(sys.argv[3],datetime.datetime.now().strftime('%Y%m%d%H%M%S')))
    json.dump(r,open(f,'w'),indent=1,ensure_ascii=False); print('JSON:',f)
print('committed:',r['committed']); print('cambios:',len(r['changes'])); [print(' ',c) for c in r['changes']]
bad=[c for c in r['checks'] if c.startswith('FAIL')]
print('checks:',len(r['checks']),'fallos:',len(bad)); [print(' ',c) for c in r['checks'] if sys.argv[3]!='dry' or c.startswith('FAIL') or 'cuota' in c]
PY
rm -f "$out"
