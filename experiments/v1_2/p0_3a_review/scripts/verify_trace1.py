#!/usr/bin/env python3
"""Verify the NEW trace1 (LUT2 brackets, idx, final z) against input_exact internals."""
import json, sys, collections, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3a_input')
import input_exact as E
F32=np.float32
tr=json.load(open('data/trace1.json'))
cases=json.load(open('inputs/newcases.json'))['cases']

def internals(rgb):
    r,g,b=(F32(F32(int(v))*F32(1/65535)) for v in rgb)
    R,G,B=E._decode_pq(r),E._decode_pq(g),E._decode_pq(b)
    Z=E.fma(F32(E.RGB2XYZ[8]),B,F32(F32(E.RGB2XYZ[5])*G))
    X=E.fma(F32(E.RGB2XYZ[6]),B,E.fma(F32(E.RGB2XYZ[0]),R,F32(F32(E.RGB2XYZ[3])*G)))
    Y=E.fma(F32(E.RGB2XYZ[7]),B,E.fma(F32(E.RGB2XYZ[4]),G,F32(F32(E.RGB2XYZ[1])*R)))
    L=E.fma(F32(E.XYZ2LMS[3]),Y,E.fma(F32(E.XYZ2LMS[0]),X,F32(F32(E.XYZ2LMS[6])*Z)))
    M=E.fma(F32(E.XYZ2LMS[4]),Y,F32(F32(F32(E.XYZ2LMS[1])*X)+F32(F32(E.XYZ2LMS[7])*Z)))
    S=F32(F32(E.XYZ2LMS[8])*Z)
    return L,M,S

def refine(cc):
    c=F32(min(max(float(cc),0.0),10000.0)); c=F32(abs(c))
    x=E.fma(F32(8),c,F32(1)); u=F32(E.fast_ln(x)*F32(83.4796219))
    j0=int(np.trunc(u)); fr=F32(u-F32(j0)); j0=max(0,min(j0,942))
    z0=E.fma(F32(E.LUT1[j0+1]-E.LUT1[j0]),fr,E.LUT1[j0])
    j=int(np.trunc(z0)); L2=lambda k: F32(E.LUT2[max(0,min(k,1024))])
    a=L2(j); b=L2(j+1)
    if c<=a: idx,lo,hi,br=j-1,L2(j-1),a,'j-1'
    elif c>b: idx,lo,hi,br=j+1,b,L2(j+2),'j+1'
    else: idx,lo,hi,br=j,a,b,'j'
    return float(c),float(z0),float(E.nonlinearity(cc)),idx,float(lo),float(hi),j,br

def uniq(addr):
    out={}
    for r in tr['rec'][addr]:
        out.setdefault(r['x'],r)
    return out
rS=uniq('0x7ffff7787d30'); rL=uniq('0x7ffff7787d99'); rM=uniq('0x7ffff7788199'); rz=uniq('0x7ffff77881e3')
spec=[('S',2,rS,'xmm14','xmm16','xmm26','ebp'),('L',0,rL,'xmm12','xmm0','xmm31','ebx'),('M',1,rM,'xmm13','xmm16','xmm15','eax')]
maxc=maxlo=maxhi=maxz=0.0; idxmis=0; brcnt=collections.Counter(); brmis=0
per=[]
for x,case in enumerate(cases):
    L,M,S=internals(case['rgb16'])
    vals=[L,M,S]
    row={'x':x,'rgb16':case['rgb16'],'ch':{}}
    for ch,ci,recs,cr,lor,hir,idxr in spec:
        c,z0,z,idx,lo,hi,j,br=refine(vals[ci])
        r=recs[x]
        ct=float(F32(r['xmm'][cr][0])); lot=float(F32(r['xmm'][lor][0])); hit=float(F32(r['xmm'][hir][0])); idxt=r['gpr'][idxr] & 0xffffffff
        maxc=max(maxc,abs(ct-c)); maxlo=max(maxlo,abs(lot-lo)); maxhi=max(maxhi,abs(hit-hi))
        if (idx & 0xffffffff)!=idxt: idxmis+=1
        brcnt[br]+=1
        # branch determined from JIT's own idx and j
        if idxt==(j-1)&0xffffffff: jbr='j-1'
        elif idxt==(j+1)&0xffffffff: jbr='j+1'
        elif idxt==j: jbr='j'
        else: jbr='other'
        if jbr!=br: brmis+=1
        row['ch'][ch]={'c_trace':ct,'c_model':c,'lo_trace':lot,'lo_model':lo,'hi_trace':hit,'hi_model':hi,
                       'idx_trace':idxt,'idx_model':idx,'j':j,'branch_model':br,'branch_jit':jbr,'z_model':z,'z0':z0}
    r=rz[x]
    zt={'S':float(F32(r['xmm']['xmm0'][0])),'L':float(F32(r['xmm']['xmm1'][0])),'M':float(F32(r['xmm']['xmm2'][0]))}
    for ch,ci,recs,cr,lor,hir,idxr in spec:
        c,z0,z,idx,lo,hi,j,br=refine(vals[ci])
        maxz=max(maxz,abs(zt[ch]-z))
        row['ch'][ch]['z_trace']=zt[ch]
    per.append(row)
print('channels:',64*3)
print('max |c_trace - c_model|       =',maxc)
print('max |lo_trace - lo_model|     =',maxlo)
print('max |hi_trace - hi_model|     =',maxhi)
print('max |z_trace - z_model|       =',maxz)
print('idx mismatches                =',idxmis)
print('branch counts (model)         =',dict(brcnt))
print('branch mismatches (JIT idx vs model branch) =',brmis)
# non-j branch examples
for ch in ['S','L','M']:
    ex=[r for r in per if r['ch'][ch]['branch_model']!='j']
    print(ch,'non-j branch cases:',[(r['x'],r['rgb16'],r['ch'][ch]['branch_model'],r['ch'][ch]['idx_trace']) for r in ex][:6], 'count',len(ex))
json.dump({'max_c':maxc,'max_lo':maxlo,'max_hi':maxhi,'max_z':maxz,'idx_mismatch':idxmis,
 'branch_counts':dict(brcnt),'branch_mismatch':brmis,'per_case':per}, open('data/trace1_check.json','w'),indent=1)
