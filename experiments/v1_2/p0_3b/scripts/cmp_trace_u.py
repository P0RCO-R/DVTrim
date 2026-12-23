import json, sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E
cases=json.load(open('/mnt/data/DV/work/v1_2/p0_3a_review/inputs/fraccases.json'))['cases']
tr=json.load(open('data/trace_u_frac.json'))['rec']
def bypix(key): return {r['pix']:r for r in tr[key]}
S=bypix('0x736'); U=bypix('0x7f9'); XML=bypix('0x968'); UML=bypix('0xac8'); Z=bypix('0x11e3')
# channel mapping established by x/u/z match:
#   scalar fast_ln 0x736 = M;  2-lane fast_ln 0x968 = [L, S]
#   final z at 0x11e3: xmm0=S, xmm1=L, xmm2=M
bad=[]
for pix,c in enumerate(cases):
    dbg={}; E.rgb16_to_ipt(c['rgb16'], debug=dbg)
    checks=[('M','x_S',S[pix]['x_S'],dbg['M']['x']), ('M','u_S',U[pix]['u_S'],dbg['M']['u']),
            ('L','x_ML0',XML[pix]['x_ML'][0],dbg['L']['x']), ('L','u_ML0',UML[pix]['u_ML'][0],dbg['L']['u']),
            ('S','x_ML1',XML[pix]['x_ML'][1],dbg['S']['x']), ('S','u_ML1',UML[pix]['u_ML'][1],dbg['S']['u'])]
    for ch,tag,cap,mod in checks:
        if cap!=mod: bad.append((ch,tag,pix,c['rgb16'],cap,mod,cap-mod))
print('x/u mismatches:',len(bad),'of',64*6)
for b in bad[:10]: print(' ',b)
nb=0; maxd=0.0
for pix,c in enumerate(cases):
    dbg={}; E.rgb16_to_ipt(c['rgb16'], debug=dbg)
    for li,ch in enumerate(['S','L','M']):
        cap=Z[pix]['xmm%d'%li][0]; mod=dbg[ch]['z']
        if cap!=mod: nb+=1; maxd=max(maxd,abs(cap-mod))
print('z mismatches:',nb,'of 192, maxd',maxd)
