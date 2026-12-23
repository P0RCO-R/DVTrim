import json, sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E
F32=np.float32
cases=json.load(open('inputs/newcases.json'))['cases']
tr=json.load(open('data/trace_steps_new.json'))['rec']
def bypix(k): return {r['pix']:r for r in tr[k]}
R={k:bypix(k) for k in ['0x736','0x76a','0x7da','0x7ed','0x7f9','0x968','0x9ad','0x9ff','0xaa2','0xab2','0xac8']}

def steps(c):
    """replicate fast_ln intermediate values for one channel; returns dict"""
    c=F32(c)
    x=E.fma(F32(8.0),c,F32(1.0))
    bits=int(np.float32(x).view(np.uint32)); mant=bits&0x7fffff; edx=(mant>>22)^0x7f
    Ev=(bits>>23)-edx
    y=np.uint32((edx<<23)|mant).view(np.float32)
    t=F32(y+F32(-1.0)); t2=F32(t*t)
    P=E.fma(F32(0.0511197634),t2,F32(0.149719939)); Pt2=F32(P*t2)
    c117t2=F32(F32(0.117939234)*t2)
    a0=F32(F32(-0.16862005)-c117t2)
    b0=E.fma(a0,t2,F32(-0.249912113)); c0=E.fma(b0,t2,F32(-0.500001073))
    even=F32(c0*t2)
    d1=F32(Pt2+F32(0.199806675)); b1=E.fma(d1,t2,F32(0.333334357)); c1=E.fma(b1,t2,F32(1.0))
    odd=F32(c1*t)
    ln=F32(E.fma(F32(Ev),F32(0.693147182),even)+odd)
    u=F32(ln*F32(83.4796219))
    evenE=float(E.fma(F32(Ev),F32(0.693147182),even))
    return dict(x=float(x),t=float(t),t2=float(t2),E=float(Ev),even=float(even),odd=float(odd),evenE=evenE,ln=float(ln),u=float(u))

# need channel c values: recompute from model debug (x gives c via inverse? use rgb16_to_ipt debug only gives x, not c)
# add c to debug by recomputing from x: c=(x-1)/8; but x is float32 rounded. Instead patch debug to store c.

bad={k:[] for k in ['x','t','t2','E','even','odd','ln','u','x_L','x_S','t_L','t_S','t2_L','t2_S','P_L','E_LS','ln_LS','u_LS','evenprod_LS']}
for pix,c in enumerate(cases):
    dbg={}; E.rgb16_to_ipt(c['rgb16'], debug=dbg)
    # scalar M
    sM=steps(dbg['M']['c'])
    for k,capk in [('x','0x736'),('t','0x76a'),('t2','0x76a'),('E','0x7da'),('even','0x7da'),('odd','0x7da'),('ln','0x7ed'),('u','0x7f9')]:
        cap=R[capk][pix].get(k+'_M')
        if cap is not None and cap!=sM[k]: bad[k].append((pix,c['rgb16'],cap,sM[k],cap-sM[k]))
    # 2-lane L,S
    sL=steps(dbg['L']['c']); sS=steps(dbg['S']['c'])
    if R['0x968'][pix]['x_LS'] != [sL['x'],sS['x']]: bad['x_L'].append((pix,'x_LS',R['0x968'][pix]['x_LS'],[sL['x'],sS['x']]))
    if R['0x9ad'][pix]['t_S']!=sS['t']: bad['t_S'].append((pix,c['rgb16'],R['0x9ad'][pix]['t_S'],sS['t']))
    if R['0x9ad'][pix]['t2_S']!=sS['t2']: bad['t2_S'].append((pix,c['rgb16'],R['0x9ad'][pix]['t2_S'],sS['t2']))
    if R['0x9ff'][pix]['t_L']!=sL['t']: bad['t_L'].append((pix,c['rgb16'],R['0x9ff'][pix]['t_L'],sL['t']))
    if R['0x9ff'][pix]['t2_L']!=sL['t2']: bad['t2_L'].append((pix,c['rgb16'],R['0x9ff'][pix]['t2_L'],sL['t2']))
    # P_L = P of L
    PL=E.fma(F32(0.0511197634),F32(sL['t2']),F32(0.149719939))
    if R['0x9ff'][pix]['P_L']!=float(PL): bad['P_L'].append((pix,c['rgb16'],R['0x9ff'][pix]['P_L'],float(PL)))
    # ln_LS lanes and u_LS lanes
    # 0xab2 is *before* vaddps: xmm11 = even + E*ln2, xmm0 = odd*t
    if R['0xab2'][pix]['evenE_LS']!=[sL['evenE'],sS['evenE']]: bad['ln_LS'].append(('evenE',pix,c['rgb16'],R['0xab2'][pix]['evenE_LS'],[sL['evenE'],sS['evenE']]))
    ln_cap=[F32(R['0xab2'][pix]['evenE_LS'][i])+F32(R['0xab2'][pix]['ln_LS'][i]) for i in range(2)]
    if [float(v) for v in ln_cap]!=[sL['ln'],sS['ln']]: bad['ln_LS'].append(('ln',pix,c['rgb16'],[float(v) for v in ln_cap],[sL['ln'],sS['ln']]))
    if R['0xac8'][pix]['u_LS']!=[sL['u'],sS['u']]: bad['u_LS'].append((pix,c['rgb16'],R['0xac8'][pix]['u_LS'],[sL['u'],sS['u']]))
    # E lanes at 0xaa2 and even products lanes
    if R['0xaa2'][pix]['E_LS']!=[float(sL['E']),float(sS['E'])]: bad['E_LS'].append((pix,c['rgb16'],R['0xaa2'][pix]['E_LS'],[sL['E'],sS['E']]))
    if R['0xaa2'][pix]['evenprod_LS']!=[sL['even'],sS['even']]: bad['evenprod_LS'].append((pix,c['rgb16'],R['0xaa2'][pix]['evenprod_LS'],[sL['even'],sS['even']]))
print('step mismatches:')
for k,v in bad.items():
    if v: print(' ',k,len(v),'e.g.',v[:2])
if not any(bad.values()): print('  NONE: all captured fast_ln intermediates bit-identical to model')
