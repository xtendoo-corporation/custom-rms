# Genera extracto Norma 43 de prueba (NO real) para el diario Caixabank EUR ·4941 de RMS PROAUDIO
def amt(x,n=14): return str(int(round(x*100))).zfill(n)
import os
ent,off,acc=(os.environ.get('N43_CAI1_ENT','9999'),os.environ.get('N43_CAI1_OFF','0001'),os.environ.get('N43_CAI1_ACC','0000000001'))  # datos bancarios ficticios; los reales por entorno
movs=[('D',605.00,'TRANSF FACTU/2026/11/0007','261201'),
      ('D',748.00,'TRANSF FACTU/2026/11/0001','261201'),
      ('D',15.50,'COMISION MANTENIMIENTO','261201'),
      ('H',1000.00,'EFECTO PAGARE VTO','261201')]
L=[]
L.append('11'+ent+off+acc+'261201'+'261201'+'2'+amt(0)+'978'+'3'+'RMS PROAUDIO'.ljust(26)[:26]+'    ')
nd=nh=td=th=0
for dh,imp,txt,f in movs:
    L.append('22    '+'0000'+f+f+'06'+'100'+('1' if dh=='D' else '2')+amt(imp)+'0000000000'+'000000000000'+'0000000000000000')
    L.append('2301'+txt.ljust(38)[:38]+' '*38)
    if dh=='D': nd+=1; td+=imp
    else: nh+=1; th+=imp
bal=th-td
L.append('33'+ent+off+acc+str(nd).zfill(5)+amt(td)+str(nh).zfill(5)+amt(th)+('2' if bal>=0 else '1')+amt(abs(bal))+'978'+'    ')
L.append('88'+'9'*18+str(len(L)).zfill(6)+' '*54)
open('extracto_prueba_CAI1.n43','w',encoding='latin-1').write('\r\n'.join(x.ljust(80)[:80] for x in L)+'\r\n')
print('\n'.join(L))
