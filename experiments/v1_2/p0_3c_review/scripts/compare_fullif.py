import sys, json, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
sys.path.insert(0,str(HERE/'scripts'))
from model import *
F=np.float32
mapnew=json.load(open(HERE/'inputs/rampnew_map.json')); codes=np.array(mapnew['codes'])
ipt=np.array([rgb16_to_ipt((int(c),)*3) for c in codes],dtype=np.float32)
p=get_params(ROOT/'work/cmtest/neutral_cm29_v205.xml')
ch=chain(ipt,p,'exact'); If=ch['If']
d=json.load(open(HERE/'data/fullif_rampnew.json'))
res={'entries':{'A':len(d['A']),'B':len(d['B'])},'stride_note':'all hits captured (ignore_count ineffective); every 8-pixel chunk of every row, two passes'}
allrows={}
for tag in ('A','B'):
    rows={}; bad_off=0; second_vals=[]
    for i,(r,v) in enumerate(d[tag]):
        r=int(r)
        if 0<=r<1080:
            rows.setdefault(r,[]).append(v)
        else:
            bad_off+=1
            second_vals.append(v)
    vals={}
    incons=[]
    for r,vs in rows.items():
        if len(set(vs))!=1: incons.append(int(r))
        vals[r]=F(vs[0])
    exp_rows=set(range(0,1080,2)) if tag=='A' else set(range(1,1080,2))
    missing=sorted(exp_rows-set(rows)); extra=sorted(set(rows)-exp_rows)
    bad=[]; ulps=[]
    for r in sorted(rows):
        u=int(abs(int(vals[r].view(np.int32))-int(If[r].view(np.int32))))
        ulps.append(u)
        if u: bad.append({'row':r,'code':int(codes[r]),'ulp':u,'jit':float(vals[r]),'exact':float(If[r])})
    firstset=set(float(x) for x in vals.values())
    second_match=sum(1 for v in second_vals if float(v) in firstset)
    res[tag]={'instances':sum(len(v) for v in rows.values()),'rows':len(rows),'offmap_entries_second_pass':bad_off,
              'second_pass_values':len(second_vals),'second_pass_values_in_first_pass_set':second_match,
              'instances_per_row_min':min(len(v) for v in rows.values()),
              'instances_per_row_max':max(len(v) for v in rows.values()),
              'inconsistent_rows':incons,'missing_expected_rows':missing,'extra_rows':extra,
              'rows_compared':len(rows),'nonzero_ulp':len(bad),'max_ulp':int(max(ulps) if ulps else -1),'bad':bad}
    allrows.update({r:float(vals[r]) for r in vals})
    print(tag, {k:v for k,v in res[tag].items() if k!='bad'})
res['all_1080_rows_covered']= (len(allrows)==1080 and set(allrows)==set(range(1080)))
res['union_rows']=len(allrows)
json.dump(res,open(HERE/'data/fullif_compare.json','w'),indent=1)
print('all_1080_rows_covered',res['all_1080_rows_covered'],'union',res['union_rows'])
