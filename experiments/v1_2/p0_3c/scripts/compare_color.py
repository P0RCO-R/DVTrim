import re, json, sys, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE)); sys.path.insert(0,str(HERE/'scripts')); sys.path.insert(0,str(ROOT/'cm_offline_reverse/python'))
import tone_exact as te
from cm_offline_input_exact import rgb16_to_ipt
from cm_offline_ref import parse_xml
from cm29_params import CM29Params
F=np.float32
def parse(path):
    txt=open(path).read(); blocks=txt.split('=== HIT '); d={}
    for b in blocks[1:]:
        addr=int(b.split('\n',1)[0].split()[0],16); d[addr]=b
    def lane(addr,key):
        b=d.get(addr,''); m=re.search(key+r'\s*\[([^\]]*)\]',b)
        return F(float(m.group(1).split(',')[0])) if m else None
    def fval(addr,pat):
        b=d.get(addr,''); m=re.search(pat,b); return F(float(m.group(1))) if m else None
    out={}
    out['I_adj']=lane(0x7ffff7788a9f,r'ymm0 I_adj')
    out['P']=fval(0x7ffff7788a9f,r'\[rsp\+0xa0\] P = ([^ ]+)')
    out['T']=fval(0x7ffff7788a9f,r'\[rsp\+0x120\] T = ([^ ]+)')
    out['fastln']=lane(0x7ffff7788c3e,r'ymm6 fastln')
    out['x_pow']=lane(0x7ffff7788de8,r'ymm4 x_pow')
    out['rational']=lane(0x7ffff7788e00,r'ymm1 rational')
    out['ln_rat']=lane(0x7ffff7788f32,r'ymm4 ln_rat')
    out['cbrt']=lane(0x7ffff7789004,r'ymm8 cbrt')
    out['z']=lane(0x7ffff778907b,r'ymm1 z')
    out['y_raw']=lane(0x7ffff7789089,r'ymm1 y_raw')
    out['y']=lane(0x7ffff77890a3,r'ymm4 y_clamped')
    out['power_ln']=lane(0x7ffff7789130,r'ymm4 power_ln')
    out['If']=lane(0x7ffff77891f7,r'ymm4\?')
    out['P_gain']=lane(0x7ffff7789285,r'ymm2 P_gain')
    out['T_gain']=lane(0x7ffff7789285,r'ymm0 T_gain')
    out['gain_edge']=lane(0x7ffff7789285,r'ymm3 gain\*edge')
    out['final_scale']=lane(0x7ffff77892dc,r'ymm3 final_scale')
    out['P_scaled']=lane(0x7ffff77892e4,r'ymm4 P_scaled')
    out['T_scaled']=lane(0x7ffff77892e4,r'ymm0 T_scaled')
    out['c1']=fval(0x7ffff7788de8,r'\[rsp\+0x670\] c1 = ([^ ]+)')
    out['c2']=fval(0x7ffff7788de8,r'\[rsp\+0x570\] c2 = ([^ ]+)')
    out['c3']=fval(0x7ffff7788de8,r'\[rsp\+0x380\] c3 = ([^ ]+)')
    out['power']=fval(0x7ffff7788de8,r'\[rsp\+0x7a0\] power = ([^ ]+)')
    return out
def expected(rgb, xml):
    l1,trim,smin,smax,tmin,tmax=parse_xml(xml)
    p=CM29Params.from_l1_l2(l1,source_min_nits=smin,source_max_nits=smax,target_min_nits=tmin,target_max_nits=tmax,trim=trim)
    ipt=np.array(rgb16_to_ipt(rgb),dtype=np.float32)
    I,P,T=ipt
    rad=np.sqrt(te._fma(T,T,(P*P).astype(np.float32))).astype(np.float32)
    I_adj=te._fma(np.float32(p.chroma_weight),rad,I).astype(np.float32)
    x=te.fast_pow(I_adj,np.float32(p.sor))
    num=te._fma(np.float32(p.c2),x,np.float32(p.c1)); den=te._fma(x,np.float32(p.c3),np.float32(1.0))
    rat=np.maximum((num/den).astype(np.float32),np.float32(0)).astype(np.float32)
    z=te.fast_cbrt(rat)
    y=np.maximum(te._fma(z,np.float32(p.slope),np.float32(p.offset)),np.float32(0)).astype(np.float32)
    If=te.fast_pow(y,np.float32(p.power))
    half=np.float32(0.5)
    num_s=te._fma((half*I_adj).astype(np.float32),If,If); den_s=te._fma((half*If).astype(np.float32),I_adj,I_adj)
    den_s=np.maximum(den_s,te.CHROMA_EPS).astype(np.float32)
    s=(num_s/den_s).astype(np.float32); s=(np.minimum(np.maximum(s,np.float32(0.5)),np.float32(2.0))*np.float32(p.edge_weight)).astype(np.float32)
    Pg=(s*P).astype(np.float32); Tg=(s*T).astype(np.float32)
    m=np.maximum(np.abs(Pg),np.abs(Tg)).astype(np.float32)
    scale=np.where(m<=te.TARGET_MAX_DEFAULT,te.PT_SCALE,(np.float32(32.0)/np.maximum(m,te.CHROMA_EPS)).astype(np.float32))
    Ps=np.minimum(np.maximum((Pg*scale).astype(np.float32),np.float32(-32.0)),np.float32(32.0)).astype(np.float32)
    Ts=np.minimum(np.maximum((Tg*scale).astype(np.float32),np.float32(-32.0)),np.float32(32.0)).astype(np.float32)
    return dict(I_adj=I_adj,fastln=te.fast_ln(np.array([I_adj],np.float32))[0],x_pow=x,rational=rat,ln_rat=te.fast_ln(np.array([rat],np.float32))[0],cbrt=z,z=z,y_raw=y,y=y,power_ln=te.fast_ln(np.array([y],np.float32))[0],If=If,P_gain=Pg,T_gain=Tg,gain_edge=s,final_scale=scale,P_scaled=Ps,T_scaled=Ts,c1=np.float32(p.c1),c2=np.float32(p.c2),c3=np.float32(p.c3),power=np.float32(p.power),P=P,T=T,slope=np.float32(p.slope),offset=np.float32(p.offset),chroma=np.float32(p.chroma_weight),edge=np.float32(p.edge_weight))
cases=[('colneutral',(40000,10000,10000),ROOT/'work/cmtest/neutral_cm29_v205.xml'),
       ('colchroma',(40000,10000,10000),ROOT/'work/cmtest/field_6.xml'),
       ('coledge',(40000,10000,10000),ROOT/'work/cmtest/field_7.xml'),
       ('colsatur',(65535,0,0),ROOT/'work/cmtest/neutral_cm29_v205.xml'),
       ('gammaneutral',(30000,30000,30000),ROOT/'work/reverse_tone/t5.xml'),
       ('liftgamma',(30000,30000,30000),ROOT/'work/cmtest/t_lift_gamma.xml')]
res={}
keys=['I_adj','P','T','fastln','x_pow','rational','ln_rat','cbrt','z','y_raw','y','power_ln','If','P_gain','T_gain','gain_edge','final_scale','P_scaled','T_scaled','c1','c2','c3','power']
for tag,rgb,xml in cases:
    cap=parse(HERE/f'logs/cap_{tag}.txt'); exp=expected(rgb,xml)
    row={}
    for k in keys:
        cv=cap.get(k); ev=exp.get(k)
        if cv is None or ev is None: row[k]=None; continue
        row[k]={'cap':float(cv),'exp':float(ev),'ulp':int(abs(int(np.float32(cv).view(np.int32))-int(np.float32(ev).view(np.int32))))}
    res[tag]=row
    print(f'{tag}: ' + ' '.join(f"{k}:{row[k]['ulp']}" for k in keys if row[k] and row[k]['ulp']!=0) + (' ALL0' if all((row[k] is None or row[k]['ulp']==0) for k in keys) else ''))
    print('   params c1/c2/c3/power/slope/offset/chroma/edge:', row['c1']['cap'],row['c2']['cap'],row['c3']['cap'],row['power']['cap'],float(exp['slope']),float(exp['offset']),float(exp['chroma']),float(exp['edge']))
json.dump(res,open(HERE/'data/color_compare.json','w'),indent=2,default=float)
