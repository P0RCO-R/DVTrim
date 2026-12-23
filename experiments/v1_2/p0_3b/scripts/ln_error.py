#!/usr/bin/env python3
"""Quantify JIT (kernel A) fast_ln approximation error vs np.log, and old model error."""
import sys, json, importlib.util, numpy as np
sys.path.insert(0,'/mnt/data/DV/work/v1_2/p0_3b_input')
import input_exact_v2 as E2
spec=importlib.util.spec_from_file_location('E1','/mnt/data/DV/work/v1_2/p0_3a_input/input_exact.py')
E1=importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
F32=np.float32
# grid: x=1+8c, c in [1e-6,10000]; plus dense x in [1,2]
rng=np.random.default_rng(1)
c=np.concatenate([np.logspace(-6,4,60000), np.linspace(0,10000,40000)])
x=(1.0+8.0*c).astype(np.float32)
x=np.concatenate([x, np.linspace(1.0,2.0,100000).astype(np.float32)])
x=x[x>0]
maxe_new=0; maxe_old=0; arg_new=None; arg_old=None
for v in x:
    true=float(np.log(np.float64(v)))
    en=abs(float(E2.fast_ln(v))-true); eo=abs(float(E1.fast_ln(v))-true)
    if en>maxe_new: maxe_new=en; arg_new=float(v)
    if eo>maxe_old: maxe_old=eo; arg_old=float(v)
out={'grid_n':int(len(x)),'max_ln_err_new':maxe_new,'argmax_x_new':arg_new,
     'max_u_err_new':maxe_new*83.4796219,
     'max_ln_err_old':maxe_old,'argmax_x_old':arg_old,'max_u_err_old':maxe_old*83.4796219}
print(out)
json.dump(out,open('data/ln_error.json','w'),indent=1)
