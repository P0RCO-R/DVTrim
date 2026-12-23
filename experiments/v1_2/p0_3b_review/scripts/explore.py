import sys, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E
def evalrgb(rgb):
    d={}; E.rgb16_to_ipt(rgb, debug=d)
    return d
# scan R with G=B=30000, and neutral
for name,gen in [('neutral',lambda k:(k,k,k)),('Rvar',lambda k:(k,30000,30000)),('Gvar',lambda k:(30000,k,30000)),('Bvar',lambda k:(30000,30000,k))]:
    hi_in=[];hi_out=[];lo_in=[];lo_out=[];fb=[];near=[]
    for k in range(65536):
        d=evalrgb(gen(k))
        for ch in 'LMS':
            f=d[ch]['frac']
            if 0.99987<=f<0.9999: hi_in.append((k,ch,f))
            elif 0.9999<f<=0.99993: hi_out.append((k,ch,f))
            elif 0.9997e-4<=f<=1e-4: lo_in.append((k,ch,f))
            elif 1e-4<f<=1.003e-4: lo_out.append((k,ch,f))
            if d[ch]['fallback_frac']: fb.append((k,ch,f))
            if 0.999<=f<0.9999: near.append((k,ch,f))
    print(name,'hi_in',len(hi_in),'hi_out',len(hi_out),'lo_in',len(lo_in),'lo_out',len(lo_out),'fb',len(fb),'near',len(near))
    print('  hi_in e.g.',hi_in[:3],'hi_out',hi_out[:3],'lo_in',lo_in[:3],'lo_out',lo_out[:3])
