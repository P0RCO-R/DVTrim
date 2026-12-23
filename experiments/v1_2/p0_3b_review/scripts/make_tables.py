#!/usr/bin/env python3
import json
vp=json.load(open('data/verify_pre.json'))['cases']
ta=json.load(open('data/trace_analysis.json'))['cases']
by={r['pix']:r for r in ta}
def fmt(v):
    if v==0: return '0'
    return '%.6g'%v
# 64-case table
lines=['| x | 类别 | RGB16 | 捕获 I / P / T | v2 max\\|Δ\\| | 旧 max\\|Δ\\| | v2=0.0? |','|---|---|---|---|---|---|---|']
for r in vp:
    c=r['cap']
    lines.append('| %d | %s | (%d,%d,%d) | %.7g / %.7g / %.7g | %s | %s | %s |'%(
        r['x'],r['kind'],r['rgb16'][0],r['rgb16'][1],r['rgb16'][2],c[0],c[1],c[2],
        fmt(r['maxabs_v2']),fmt(r['maxabs_old']),'是' if r['maxabs_v2']==0 else '否'))
open('data/table_cases.md','w').write('\n'.join(lines)+'\n')
# fallback key table
lines=['| x | RGB16 | c (L,M,S) | u (L,M,S) | frac (L,M,S) | JIT mask (L,M,S) | 回退模式 | z0 vs z (回退通道) |','|---|---|---|---|---|---|---|---|']
keys=[13,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63]
for pix in keys:
    r=by[pix]
    c={ch:0 for ch in 'LMS'}
    # c from cases json channels
    cj=json.load(open('inputs/review_cases.json'))['cases'][pix]
    for ch in 'LMS': c[ch]=cj['channels'][ch]['x']  # placeholder overwritten below
    # recompute c properly from model debug
    import sys; sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
    import input_exact_v2 as E
    d={}; E.rgb16_to_ipt(r['rgb16'],debug=d)
    z0s=';'.join('%s:%.6g/%.6g'%(ch,r['v2_z0'][ch],r['jit_z'][ch]) for ch in 'LMS' if r['jit_fb'][ch])
    lines.append('| %d | (%d,%d,%d) | %.5g, %.5g, %.5g | %.6g, %.6g, %.6g | %.6g, %.6g, %.6g | %d,%d,%d | %s | %s |'%(
        pix,r['rgb16'][0],r['rgb16'][1],r['rgb16'][2],d['L']['c'],d['M']['c'],d['S']['c'],
        r['jit_u']['L'],r['jit_u']['M'],r['jit_u']['S'],r['jit_frac']['L'],r['jit_frac']['M'],r['jit_frac']['S'],
        r['mask']['L'],r['mask']['M'],r['mask']['S'],r['fbpat'] or '—',z0s or '—'))
open('data/table_fallback.md','w').write('\n'.join(lines)+'\n')
print('tables written')
