#!/usr/bin/env python3
"""Build results_p0_3a.json from the captured data and models."""
import hashlib, json, os, sys, subprocess
import numpy as np
sys.path.insert(0, '/mnt/data/DV/work/v1_2/p0_3a_input')
sys.path.insert(0, '/mnt/data/DV/work/reverse_tone')
sys.path.insert(0, '/mnt/data/DV/work/reverse_lut')
import input_exact as E
import cm_offline_tone as T
import cm_offline_lut as L
F32 = np.float32

def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()

cases = json.load(open('inputs/cases.json'))['cases']
A = np.load('data/a_row0_planes.npy')
trace_c = json.load(open('data/trace_corr.json'))
trace_m = json.load(open('data/trace_m.json'))
trace_nl = json.load(open('data/trace_nl.json'))
mats = json.load(open('data/mats.json'))

# --- per-case table ---
rows = []
res = []
for x, c in enumerate(cases):
    m = E.rgb16_to_ipt(c['rgb16'])
    cap = [float(A[k, x]) for k in range(3)]
    mod = [float(m[k]) for k in range(3)]
    d = [cap[k]-mod[k] for k in range(3)]
    res.append(d)
    rows.append({'x': x, 'kind': c['kind'], 'rgb16': c['rgb16'],
                 'captured_ipt': cap, 'model_ipt': mod, 'residual': d,
                 'label': 'official_measured'})
res = np.array(res)
stats = {'max_abs_per_plane': np.abs(res).max(axis=0).tolist(),
         'mean_abs_per_plane': np.abs(res).mean(axis=0).tolist(),
         'max_overall': float(np.abs(res).max()),
         'n_exact': int((np.abs(res).max(axis=1) == 0).sum()),
         'n_total': len(cases)}

# --- trace verification ---
def internals(c):
    r, g, b = (F32(F32(int(v))*F32(1/65535)) for v in c)
    R, G, B = E._decode_pq(r), E._decode_pq(g), E._decode_pq(b)
    Z = E.fma(F32(E.RGB2XYZ[8]), B, F32(F32(E.RGB2XYZ[5])*G))
    X = E.fma(F32(E.RGB2XYZ[6]), B, E.fma(F32(E.RGB2XYZ[0]), R, F32(F32(E.RGB2XYZ[3])*G)))
    Y = E.fma(F32(E.RGB2XYZ[7]), B, E.fma(F32(E.RGB2XYZ[4]), G, F32(F32(E.RGB2XYZ[1])*R)))
    L_ = E.fma(F32(E.XYZ2LMS[3]), Y, E.fma(F32(E.XYZ2LMS[0]), X, F32(F32(E.XYZ2LMS[6])*Z)))
    M_ = E.fma(F32(E.XYZ2LMS[4]), Y, F32(F32(F32(E.XYZ2LMS[1])*X)+F32(F32(E.XYZ2LMS[7])*Z)))
    S_ = F32(F32(E.XYZ2LMS[8])*Z)
    return L_, M_, S_

r1 = trace_c['rec']['0x7ffff7787d30'][:64]   # S corr
r2 = trace_c['rec']['0x7ffff7787d99'][:64]   # L corr
r3 = trace_c['rec']['0x7ffff77881e3'][:64]   # z
rM = trace_m['rec']['0x7ffff7788199'][:64]   # M corr
zmax = 0.0; bmax = 0.0; cmax = 0.0
for x, c in enumerate(cases):
    Lc, Mc, Sc = internals(c['rgb16'])
    zL, zM, zS = r3[x]['xmm']['xmm1'][0], r3[x]['xmm']['xmm2'][0], r3[x]['xmm']['xmm0'][0]
    zmax = max(zmax, abs(zL-float(E.nonlinearity(Lc))), abs(zM-float(E.nonlinearity(Mc))), abs(zS-float(E.nonlinearity(Sc))))
    for cc, rec, lo_r, hi_r, c_r in [(Sc, r1[x], 'xmm16', 'xmm26', 'xmm14'),
                                     (Lc, r2[x], 'xmm0', 'xmm31', 'xmm12'),
                                     (Mc, rM[x], 'xmm16', 'xmm15', 'xmm13')]:
        ccl = F32(min(max(float(cc), 0.0), 10000.0))
        cmax = max(cmax, abs(float(ccl) - rec['xmm'][c_r][0]))
        xin = E.fma(F32(8), ccl, F32(1)); u = F32(E.fast_ln(xin)*F32(83.4796219))
        j0 = int(np.trunc(u)); fr = F32(u-F32(j0)); j0 = max(0, min(j0, 942))
        z0 = E.fma(F32(E.LUT1[j0+1]-E.LUT1[j0]), fr, E.LUT1[j0]); j = int(np.trunc(z0))
        L2 = lambda k: F32(E.LUT2[max(0, min(k, 1024))])
        a = L2(j); b = L2(j+1)
        if ccl <= a: lo, hi = L2(j-1), a
        elif ccl > b: lo, hi = b, L2(j+2)
        else: lo, hi = a, b
        bmax = max(bmax, abs(float(lo)-rec['xmm'][lo_r][0]), abs(float(hi)-rec['xmm'][hi_r][0]))

# --- residual attribution ---
RGB_R = (F32(0.636958), F32(0.2627), F32(0.0), F32(0.144617), F32(0.677998), F32(0.028073),
         F32(0.168881), F32(0.059302), F32(1.060985))
XYZ_R = (F32(0.400238), F32(-0.226298), F32(0.0), F32(0.707593), F32(1.165316), F32(0.0),
         F32(-0.080806), F32(0.045701), F32(0.918225))
def nl_lut1(c):
    c = F32(min(max(float(c), 0.0), 10000.0)); x = E.fma(F32(8), c, F32(1)); u = F32(E.fast_ln(x)*F32(83.4796219))
    j = int(np.trunc(u)); fr = F32(u-F32(j)); j = max(0, min(j, 942))
    return E.fma(F32(E.LUT1[j+1]-E.LUT1[j]), fr, E.LUT1[j])
def variant(rgb, lut1_direct, rounded):
    r, g, b = (F32(F32(int(v))*F32(1/65535)) for v in rgb)
    R, G, B = E._decode_pq(r), E._decode_pq(g), E._decode_pq(b)
    M_ = RGB_R if rounded else E.RGB2XYZ
    Z = E.fma(F32(M_[8]), B, F32(F32(M_[5])*G))
    X = E.fma(F32(M_[6]), B, E.fma(F32(M_[0]), R, F32(F32(M_[3])*G)))
    Y = E.fma(F32(M_[7]), B, E.fma(F32(M_[4]), G, F32(F32(M_[1])*R)))
    N_ = XYZ_R if rounded else E.XYZ2LMS
    L_ = E.fma(F32(N_[3]), Y, E.fma(F32(N_[0]), X, F32(F32(N_[6])*Z)))
    M2 = E.fma(F32(N_[4]), Y, F32(F32(F32(N_[1])*X)+F32(F32(N_[7])*Z)))
    S_ = F32(F32(N_[8])*Z)
    Lp, Mp, Sp = (nl_lut1(L_), nl_lut1(M2), nl_lut1(S_)) if lut1_direct else (E.nonlinearity(L_), E.nonlinearity(M2), E.nonlinearity(S_))
    P = E.fma(E._M4, Mp, E.fma(E._M3, Lp, F32(E._M5*Sp)))
    Tt = E.fma(E._M7, Mp, E.fma(E._M6, Lp, F32(E._M8*Sp)))
    I = E.fma(E._M1, Mp, E.fma(E._M0, Lp, F32(E._M2*Sp)))
    return [float(I), float(P), float(Tt)]
attrib = {}
for name, (ld, rd) in {
    'lut1_direct_rounded_consts': (True, True),
    'lut1_direct_exact_consts': (True, False),
    'lut2_inverse_rounded_consts': (False, True),
    'lut2_inverse_exact_consts': (False, False),
}.items():
    rr = np.array([[float(A[k, x])-variant(c['rgb16'], ld, rd)[k] for k in range(3)] for x, c in enumerate(cases)])
    attrib[name] = {'max_abs_per_plane': np.abs(rr).max(axis=0).tolist(), 'max_overall': float(np.abs(rr).max())}


# --- LUT table validity / branch counts ---
m1 = 2610.0/16384.0; m2 = 2523.0/4096.0*128.0; c1 = 3424.0/4096.0; c2 = 2413.0/128.0; c3 = 2392.0/128.0
def _eotf(e):
    e = np.maximum(e, 0.0); p = e**(1.0/m2)
    return 10000.0*((np.maximum(p-c1, 0.0))/(c2-c3*p))**(1.0/m1)
def _oetf(L):
    Y = np.maximum(L, 0.0)/10000.0
    return ((c1+c2*Y**m1)/(1.0+c3*Y**m1))**m2
tabs = {}
for name, arr, pred in [
    ('lut0', E.LUT0, _eotf(np.arange(932)*1.1/1024.0).astype(np.float32)),
    ('lut1', E.LUT1, (930.909058*_oetf((np.exp(np.arange(944)/83.4796219)-1.0)/8.0)).astype(np.float32)),
    ('lut2', E.LUT2, _eotf(np.arange(1025)*1.1/1024.0).astype(np.float32))]:
    tabs[name] = {'n_entries': int(len(arr)), 'max_rel_diff_vs_formula': float((np.abs(arr-pred)/np.maximum(np.abs(pred),1e-9)).max())}
from collections import Counter
branches = Counter()
for case in cases:
    Lc, Mc, Sc = internals(case['rgb16'])
    for cc in (Lc, Mc, Sc):
        c = F32(min(max(float(cc), 0.0), 10000.0)); x = E.fma(F32(8), c, F32(1))
        u = F32(E.fast_ln(x)*F32(83.4796219)); j0 = int(np.trunc(u)); fr = F32(u-F32(j0)); j0 = max(0, min(j0, 942))
        z0 = E.fma(F32(E.LUT1[j0+1]-E.LUT1[j0]), fr, E.LUT1[j0]); j = int(np.trunc(z0))
        L2 = lambda k: F32(E.LUT2[max(0, min(k, 1024))]); a = L2(j); b = L2(j+1)
        if c <= a: branches['j-1'] += 1
        elif c > b: branches['j+1'] += 1
        else: branches['j'] += 1

# --- end-to-end ---
import struct
def read_tif(path):
    d = open(path, 'rb').read(); ifd = struct.unpack('<I', d[4:8])[0]; n = struct.unpack('<H', d[ifd:ifd+2])[0]
    tags = {}
    for i in range(n):
        o = ifd+2+i*12; tag, typ, cnt, val = struct.unpack('<HHII', d[o:o+12]); tags[tag] = (typ, cnt, val)
    w, h = tags[256][2], tags[257][2]
    return np.frombuffer(d, dtype='<u2', offset=8, count=w*h*3).reshape(h, w, 3)
ref = read_tif('out/cases_out.tif')[0]
lut, hdr = L.load_lut()
p = T.CM29Params()
e2e = []
for x, c in enumerate(cases):
    ipt = E.rgb16_to_ipt(c['rgb16'])
    If, Pf, Tf = T.tone_map(*ipt, p)
    P_s, T_s, ip, Ee, gain, scale = L.post_tone_pt(float(ipt[1]), float(ipt[2]), float(ipt[0]), i_post=float(If))
    rgb = L.sample_rgb_u16(lut, ip, P_s, T_s)
    e2e.append([int(rgb[k]) for k in range(3)])
e2e = np.array(e2e); d = e2e - ref.astype(np.int64)
e2e_stats = {'max_abs_lsb': int(np.abs(d).max()), 'n_zero_diff': int((np.abs(d).max(axis=1) == 0).sum()), 'n_total': len(cases)}

out = {
  'task': 'P0-3a cm_offline kernel A (pre-tone IPT) exact reproduction and LUT2 role',
  'date': '2026-12-23',
  'environment': {
    'binary': '/mnt/data/DV/extracted/cm_offline',
    'version': 'cm_offline 6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da)',
    'gdb': 'GNU gdb (Fedora Linux) 18.1-1.fc44',
    'python': sys.version.split()[0], 'numpy': np.__version__,
    'invocation': 'cm_offline -m work/cmtest/neutral_cm29_v205.xml inputs/cases.tif out/cases_out.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu',
  },
  'input': {'file': 'inputs/cases.tif', 'sha256': sha('inputs/cases.tif'),
            'shape': [64, 64, 3], 'layout': 'every row identical; column x = case x',
            'cases_json': 'inputs/cases.json', 'cases_sha256': sha('inputs/cases.json')},
  'capture': {
    'gdb_script': 'gdb/capture_a.gdb', 'log': 'logs/capture_a.log',
    'method': 'hardware breakpoint at kernel A entry (0x7ffff7787000, rsi=0) to read params, then at kernel B entry (0x7ffff7788270, rsi=0) read A output buffer via A +0x30 pointer, plane stride A +0x50 (=4096); B +0x10 buffer == A output, B +0x58/+0x5c = 4096/8192.',
    'data': {'a_row0_planes': 'data/a_row0_planes.npy', 'sha256': sha('data/a_row0_planes.npy')},
    'trace_scripts': ['gdb/trace_corr.gdb', 'gdb/trace_m.gdb', 'gdb/trace_nl.gdb'],
    'trace_data': {'corr': 'data/trace_corr.json', 'm': 'data/trace_m.json', 'nl': 'data/trace_nl.json'},
  },
  'matrices_captured': {'rgb2xyz_colmajor': mats['rgb2xyz'], 'xyz2lms_colmajor': mats['xyz2lms'], 'ipt_rowmajor': mats['ipt']},
  'per_case': rows,
  'residual_stats': stats,
  'trace_verification': {'max_abs_z_trace_minus_model': zmax, 'max_abs_bracket_trace_minus_model': bmax,
                          'max_abs_clamped_c_trace_minus_model': cmax},
  'residual_attribution': attrib,
  'lut2': {
    'identity': 'LUT2[i] = PQ_EOTF(i*1.1/1024), i=0..1024 (1025 valid entries; matches ST.2084 to <=1 ULP)',
    'role': 'inverse table for the OETF refinement: j=int(z0) from LUT1, then z = idx + (c - L2[idx])/(L2[idx+1]-L2[idx]) with idx=j-1/j/j+1 chosen by comparing c with L2[j], L2[j+1]; z0 is only used when the bracket index is out of range (c==0).',
    'verdict_tone_report_lut2_auxiliary': 'refuted',
    'verdict_lut2_participates_in_final_ipt': 'confirmed',
    'verdict_final_ipt_uses_lut1_result_directly': 'refuted',
    'evidence': 'GDB traces at 0x7ffff7787d30 (S), 0x7ffff7787d99 (L), 0x7ffff7788199 (M) show c, LUT2 bracket values and integer index; z at 0x7ffff77881e3 matches the LUT2-inverse formula bit-exactly (max |dz| = 0).',
  },
  'verdicts': {
    'tone_report_lut2_auxiliary': 'refuted',
    'tone_report_pre_tone_residual_from_lut1_index': 'refuted (dominant cause: LUT1 used directly instead of LUT2 inverse; second cause: rounded matrix constants)',
    'tone_report_lut1_943_valid_entries': 'refuted (LUT1 has 944 valid entries 0..943; LUT1[943]=931.5302 matches formula; LUT1[944] is garbage)',
    'kernel_a_exact_model': 'confirmed: 0.0 max abs difference over 64 cases x 3 planes',
    'end_to_end_rgb16_zero_lsb': 'confirmed: 0 LSB over 64 cases',
  },
  'tables': tabs,
  'lut2_bracket_branch_counts': dict(branches),
  'end_to_end': e2e_stats,
  'best_model': 'input_exact.py (RGB16 -> pre-tone IPT, float32 bit-exact on 64 cases)',
  'unconfirmed': [
    'The exact branch condition for the c==0 fallback (observed: z = z0 = LUT1[0] = 6.8045e-4); modelled as idx<0 -> z0. Not tested for c near 0 other than the listed near-black cases.',
    'LUT1 index clamp in the JIT is 1023 but the table is only valid to 943; for c<=10000 the index is <=942 so the clamp is never reached. Model clamps to 942.',
    'fast_ln is the polynomial from the tone report; it was not independently dumped instruction-by-instruction, but the resulting LUT1 bracket j and z match the JIT trace exactly on all 64 cases.',
    'Only 64 cases and one XML (neutral L2, target 1) were tested; L2-trim variants were not re-run for kernel A (kernel A is before the tone map, so it should be independent of L2).',
    'The 2-lane vs scalar register schedule was not fully decoded statically; the model reproduces it via the non-fused M formula and exact constants.',
  ],
}
json.dump(out, open('results_p0_3a.json', 'w'), indent=1)
print('wrote results_p0_3a.json')
print('residual stats', stats)
print('trace verification', out['trace_verification'])
print('attribution', attrib)
print('e2e', e2e_stats)
