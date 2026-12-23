import sys, json, hashlib, struct, subprocess, numpy as np
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]; ROOT=Path('/mnt/data/DV')
def sha(p):
    h=hashlib.sha256(); h.update(Path(p).read_bytes()); return h.hexdigest()
def bits(x): return '0x%08x'%struct.unpack('<I',struct.pack('<f',float(np.float32(x))))[0]
man=json.load(open(HERE/'inputs/manifest.json'))['inputs']
full=json.load(open(HERE/'data/fullif_compare.json'))
caps=json.load(open(HERE/'data/cap_compare_review.json'))
e2e=json.load(open(HERE/'data/e2e_results.json'))
rc=json.load(open(HERE/'data/rootcause_evidence.json'))
old=json.load(open(HERE/'data/old_p03b_pipeline.json'))
val=json.load(open(HERE/'data/validate_old_on_vramp.json'))
clamp=json.load(open(HERE/'data/cap_clamp.json'))
# parameter bit patterns from the first capture (caa)
pc=caps['cases']['caa']['params']
params={}
for k,short in [('A_fast_ln:sor_slot','sor'),('A_x:c1','c1'),('A_x:c2','c2'),('A_x:c3','c3'),('A_x:power','power')]:
    v=pc[k]['jit']; params[short]={'captured':v,'bits':bits(v),'model':pc[k]['model']}
# anchor rows from full-if
mapnew=json.load(open(HERE/'inputs/rampnew_map.json')); codes=mapnew['codes']
anchors=mapnew['anchors']
res={
 'meta':{
  'task':'P0-3c independent review: kernel-B tone curve closure (CM 2.9, target 1)',
  'date':'2026-12-23','project':'/mnt/data/DV/DVTrim branch v1.2.0',
  'cm_offline':'/mnt/data/DV/extracted/cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da)',
  'cm_offline_sha256':sha(ROOT/'extracted/cm_offline'),
  'gdb':'GNU gdb (Fedora Linux) 18.1-1.fc44','python':'3.14.10','numpy':'2.5.5',
  'gpu':'GPU: none (CUDA_VISIBLE_DEVICES="", --disable-gpu)',
  'gdb_args':'--source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" --targ 1 --disable-gpu --threads 1',
  'jit':'module 0x7ffff7787000-0x7ffff77a7000; entry 0x7ffff7788270; even-row tone chain 0x7ffff7788a65; odd-row tone chain 0x7ffff778a982; a third tone chain at 0x7ffff779d7c0 is not hit for the tested inputs; ASLR disabled by gdb',
  'write_scope':'only work/v1_2/p0_3c_review/; no repo source modified; no git commit',
  'input_generation':'row-constant images: inputs/rampnew.tif code(r)=(r*173+7919)&0xffff with 7 anchors and boundary overrides; inputs/colorsnew.tif 16 new colours at rows 0..15; constant images for gdb (pure-letter names)',
  'inputs_sha256':{k:v['sha256'] for k,v in man.items()},
  'reference_sha256':{'vramp.tif':sha(ROOT/'work/cmtest/vramp.tif'),'vramp_rgb.tif':sha(ROOT/'work/cmtest/vramp_rgb.tif'),
                      'neutral_cm29_v205.xml':sha(ROOT/'work/cmtest/neutral_cm29_v205.xml'),'field_6.xml':sha(ROOT/'work/cmtest/field_6.xml')},
  'outputs_sha256':{p.name:sha(p) for p in sorted((HERE/'out').glob('*.tif')) if p.name in ('rnneutral.tif','rnliftgamma.tif','rngain.tif','colneutral.tif','colfieldx.tif','satfield.tif')},
 },
 'params_captured':params,
 'full_if_capture':full,
 'cap_compare':{'summary':caps['summary'],'cases':{k:{'desc':v['desc'],'I_adj':v['I_adj'],'I_adj_gt_1':v['I_adj_gt_1'],'n_points':v['n_points'],
                'nonzero_points':v['nonzero_points'],'nonzero_points_clamped':v['nonzero_points_clamped'],'nonzero_params':v['nonzero_params']} for k,v in caps['cases'].items()}},
 'e2e':e2e,
 'rootcause_evidence':rc,
 'old_pipeline_p03b':old,
 'old_model_on_vramp':val,
 'clamp_finding':{
   'description':'kernel-B tone base-curve input is clamp(I_adj, 0, 1); the chroma gain still uses the unclamped I_adj. JIT constants captured: upper=1.0, lower=0.0 in both even (0x7788aad/0x7788ab1) and odd (0x778a9a6/0x778a9b0) chains.',
   'clamp_constants':clamp,
   'published_model_failure':'new colours (65535,65535,0) and (0,65535,65535) under field_6 have I_adj=1.010730624 and 1.006435752; 23/28 captured intermediates differ from the published tone_exact model; 2/16 colours fail end-to-end (maxdiff 155).',
   'clamped_model_result':'with clamp(I_adj,0,1) before fast_ln/fast_pow (chroma gain unchanged) all 28 intermediates 0 ULP and 0/16 colours bad; also 0/16 on the existing satcolors.tif under field_6 (rows 6,10), which P0-3c only tested with neutral XML.',
   'scope_note':'neutral ramp max I=0.9999995 (<1) and P0-3c field_6 colour tests (patcolors, I_adj max 0.763) never hit the clamp; this is why P0-3c did not see it.',
 },
 'verdicts':{
  '1_root_cause':'confirmed',
  '2_tone_exact_0ulp':'confirmed for stated test set; new counterexample I_adj>1 (model gap, clamp)',
  '3_e2e_0lsb':'confirmed for stated cases; not universal for field_6 high-chroma colours (2/16 fail without clamp)',
  '4_p03b_64case_only':'confirmed',
  '5_old_tone_two_diffs':'confirmed',
  '6_open_items':'partially resolved: odd rows now directly captured 0 ULP; ramp_Ipost note confirmed; non-0.4 L2 (lift+gamma 0.25, gain 0.25) 0 LSB; lift+gain, gain+gamma, other target/L1 remain unconfirmed',
 },
 'unconfirmed':[
  'lift+gain and gain+gamma L2 combinations (not run)',
  'other L1/target combinations (not run)',
  'the exact point at which I_adj is clamped for chromaWeight>0 beyond the two tested colours (only 1.0107/1.0064 and 1.0 boundary tested)',
  'whether the 0x779d7c0 third tone chain is used for other configurations (0 hits in all tested neutral/field_6/L2 cases)',
 ],
 'key_files':[
  'work/v1_2/p0_3c_review/REPORT_p0_3c_review.md','work/v1_2/p0_3c_review/results_p0_3c_review.json',
  'work/v1_2/p0_3c_review/scripts/gen_inputs.py','work/v1_2/p0_3c_review/scripts/model.py',
  'work/v1_2/p0_3c_review/scripts/run_e2e.py','work/v1_2/p0_3c_review/scripts/compare_caps.py',
  'work/v1_2/p0_3c_review/scripts/compare_fullif.py','work/v1_2/p0_3c_review/scripts/rootcause_evidence.py',
  'work/v1_2/p0_3c_review/scripts/old_p03b_pipeline.py','work/v1_2/p0_3c_review/scripts/build_results_review.py',
  'work/v1_2/p0_3c_review/gdb/capture_both.gdb','work/v1_2/p0_3c_review/gdb/capture_full_if.gdb',
  'work/v1_2/p0_3c_review/gdb/probe_clamp.gdb','work/v1_2/p0_3c_review/data/fullif_rampnew.json',
  'work/v1_2/p0_3c_review/data/fullif_compare.json','work/v1_2/p0_3c_review/data/cap_compare_review.json',
  'work/v1_2/p0_3c_review/data/e2e_results.json','work/v1_2/p0_3c_review/data/rootcause_evidence.json',
  'work/v1_2/p0_3c_review/data/old_p03b_pipeline.json','work/v1_2/p0_3c_review/data/jit_region.dis',
  'work/v1_2/p0_3c_review/inputs/rampnew_map.json','work/v1_2/p0_3c_review/inputs/manifest.json',
 ],
}
json.dump(res,open(HERE/'results_p0_3c_review.json','w'),indent=1)
print('written results_p0_3c_review.json')
print('params:', {k:(v['bits'],v['captured']) for k,v in params.items()})
print('full_if:', {k:full[k] for k in ('A','B') if k in full})
