#!/usr/bin/env python3
"""Extract key numbers for REPORT_p0_3b.md."""
import json, sys, importlib.util, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E2
spec=importlib.util.spec_from_file_location('E1','/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1=importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
F32=np.float32
cases=json.load(open('inputs/newcases.json'))['cases']
tr=json.load(open('data/trace_steps_new.json'))['rec']
def bypix(k): return {r['pix']:r for r in tr[k]}
R={k:bypix(k) for k in ['0x736','0x76a','0x7da','0x7ed','0x7f9','0x968','0x9ad','0x9ff','0xaa2','0xab2','0xac8']}
def old_steps(c):
    c=F32(c); x=E1.fma(F32(8.0),c,F32(1.0))
    bits=int(np.float32(x).view(np.uint32)); mant=bits&0x7fffff; edx=(mant>>22)^0x7f; Ev=(bits>>23)-edx
    y=np.uint32((edx<<23)|mant).view(np.float32); t=F32(y+F32(-1.0)); t2=F32(t*t)
    P1=E1.fma(F32(0.0511197634),t2,F32(0.149719939)); P1=E1.fma(P1,t2,F32(0.199806675)); P1=E1.fma(P1,t2,F32(0.333334357)); P1=E1.fma(P1,t2,F32(1.0))
    P2=E1.fma(F32(0.117939234),t2,F32(-0.16862005)); P2=E1.fma(P2,t2,F32(-0.249912113)); P2=E1.fma(P2,t2,F32(-0.500001073))
    ln=F32(F32(F32(Ev)*F32(0.693147182))+F32(t*P1)+F32(t2*P2))
    return dict(x=float(x),t=float(t),t2=float(t2),E=float(Ev),ln=float(ln),u=float(F32(ln*F32(83.4796219))))

sel={}
for pix,c in enumerate(cases):
    if tuple(c['rgb16']) in [(45000,12000,30000),(1098,1098,1098),(0,0,0),(39661,43965,52804),(38537,52939,35255),(3067,36257,17895)]:
        dbg={}; E2.rgb16_to_ipt(c['rgb16'], debug=dbg)
        rec={'rgb16':c['rgb16'],'kind':c['kind'],'channels':{}}
        for ch in 'LMS':
            d=dbg[ch]
            rec['channels'][ch]={k:d[k] for k in ['c','x','u','frac','fallback_frac','z0','idx','z']}
            rec['channels'][ch]['old']=old_steps(d['c'])
        # captured intermediates for M and L/S
        rec['cap_M']={'x':R['0x736'][pix].get('x_M'),'t':R['0x76a'][pix].get('t_M'),'t2':R['0x76a'][pix].get('t2_M'),
                      'E':R['0x7da'][pix].get('E_M'),'even':R['0x7da'][pix].get('even_M'),'odd':R['0x7da'][pix].get('odd_M'),
                      'ln':R['0x7ed'][pix].get('ln_M'),'u':R['0x7f9'][pix].get('u_M')}
        rec['cap_LS']={'x':R['0x968'][pix].get('x_LS'),'t_L':R['0x9ff'][pix].get('t_L'),'t2_L':R['0x9ff'][pix].get('t2_L'),
                       't_S':R['0x9ad'][pix].get('t_S'),'t2_S':R['0x9ad'][pix].get('t2_S'),
                       'ln':R['0xab2'][pix].get('ln_LS'),'u':R['0xac8'][pix].get('u_LS')}
        sel[str(pix)]=rec
json.dump(sel,open('data/report_tables.json','w'),indent=1)
for k,v in sel.items():
    print('=== case',k,v['rgb16'],v['kind'])
    for ch in 'LMS':
        d=v['channels'][ch]; o=d['old']
        print(' %s c=%.9g x=%.9g u=%.9g frac=%.9g fb=%s z0=%.9g idx=%d z=%.9g | old ln=%.9g u=%.9g'%(ch,d['c'],d['x'],d['u'],d['frac'],d['fallback_frac'],d['z0'],d['idx'],d['z'],o['ln'],o['u']))
    print(' cap M:',{k:round(x,9) if isinstance(x,float) else x for k,x in v['cap_M'].items()})
    print(' cap LS:',{k:([round(y,9) for y in x] if isinstance(x,list) else round(x,9)) for k,x in v['cap_LS'].items()})
