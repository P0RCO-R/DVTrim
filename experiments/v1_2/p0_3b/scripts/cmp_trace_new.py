import json, sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E
cases=json.load(open('inputs/newcases.json'))['cases']
tr=json.load(open('data/trace_u_new.json'))['rec']
def bypix(k): return {r['pix']:r for r in tr[k]}
S=bypix('0x736'); U=bypix('0x7f9'); XML=bypix('0x968'); UML=bypix('0xac8'); Z=bypix('0x11e3')
FS=bypix('0xd54'); FL=bypix('0xdbf'); FM=bypix('0xe22')
bad=[]; badz=[]; badfb=[]
for pix,c in enumerate(cases):
    dbg={}; E.rgb16_to_ipt(c['rgb16'], debug=dbg)
    checks=[('M',S[pix]['x_M'],dbg['M']['x']),('M',U[pix]['u_M'],dbg['M']['u']),
            ('L',XML[pix]['x_LS'][0],dbg['L']['x']),('L',UML[pix]['u_LS'][0],dbg['L']['u']),
            ('S',XML[pix]['x_LS'][1],dbg['S']['x']),('S',UML[pix]['u_LS'][1],dbg['S']['u'])]
    for ch,cap,mod in checks:
        if cap!=mod: bad.append((ch,pix,c['rgb16'],cap,mod,cap-mod))
    for li,ch in enumerate(['S','L','M']):
        cap=Z[pix]['z_xmm%d_%s'%(li,ch)]
        if cap!=dbg[ch]['z']: badz.append((ch,pix,c['rgb16'],cap,dbg[ch]['z']))
    # fallback masks
    cap_fb={'L':FL[pix]['fb_L_ecx']&1,'S':FS[pix]['fb_S_edi']&1,'M':(FM[pix]['fb_M_k3']&1) if FM[pix]['fb_M_k3'] is not None else None}
    for ch in 'LMS':
        mod=1 if dbg[ch]['fallback_frac'] else 0
        cf=cap_fb[ch]
        if cf is None:
            # infer M from zM_pre == z0M
            cf=1 if (FM[pix]['zM_pre']==FM[pix]['z0M']) else 0
        if cf!=mod: badfb.append((ch,pix,c['rgb16'],cf,mod,dbg[ch]['frac']))
print('x/u mismatches:',len(bad))
for b in bad[:8]: print(' ',b)
print('z mismatches:',len(badz))
for b in badz[:8]: print(' ',b)
print('fallback-mask mismatches:',len(badfb))
for b in badfb[:20]: print(' ',b)
# mask availability
print('k1/k2/k3 samples:',FS[0].get('k1'),FL[0].get('k2'),FM[0].get('fb_M_k3'))
