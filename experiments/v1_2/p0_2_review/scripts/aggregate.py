#!/usr/bin/env python3
"""Aggregate the P0-2 review evidence into results_p0_2_review.json."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases

ROOT = '/mnt/data/DV'
REV = 'work/v1_2/p0_2_review'


def load(name):
    return json.load(open(os.path.join(ROOT, REV, name)))


def main():
    gen = load('results_gen.json')
    cm = load('results_cm.json')
    gdb = load('results_gdb.json')
    comp = load('results_compare.json')
    ana = load('analysis.json')['cases']
    probes = load('results_probe_l1.json')
    clamp = load('probe/clamp_probe.json')
    refmeta = load('ref_meta.json')

    out = {
        'review': dict(
            date='2026-12-23',
            subject='P0-2 independent review (v1.2.0 phase 0)',
            scope='CM2.9 target 1: L1/L2/source endpoints/CM29Params layout; new XML, RPU, cm_offline runs and GDB captures',
            constraints='no changes to DVTrim/src, DVTrim/DVTrim.py, build files or git; only work/v1_2/p0_2_review/; no DEE/dee_dv_renderer/dvcmrenderer',
        ),
        'environment': dict(
            cm_offline=dict(path='/mnt/data/DV/extracted/cm_offline',
                            version='6.0.0-alpha1 (3f9c4cea89ff043b8f4385ea7031c6bf645bc8da)',
                            sha256='9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437'),
            dovi_tool=dict(path='/home/shad/.local/bin/dovi_tool', version='2.3.4'),
            gdb='GNU gdb 18.1-1.fc44',
            python='3.14.10', numpy='2.5.5',
            input=dict(path='work/reverse_meta/meta/assets/small.tif',
                       sha256='5d252c9cd3894d937941626bca95db0c81a1267c53fb457d138991ef69ab8afd',
                       format='64x64 RGB16 PQ/BT.2020 TIFF'),
            source_format='rgb bt2020 pq u16 full 64x64 24fps',
            output_format='rgb bt709 gamma_bt1886 u16 full 64x64 24fps',
            targ=1,
            cm_offline_flags='--disable-gpu; --disable-validation for v5.1.0 XML; no --disable-validation for v2.0.5 XML',
        ),
        'commands': dict(
            generate='dovi_tool generate -x xml/orig/<case>.xml -o rpu/<case>.rpu',
            export='dovi_tool export -d all=json/<case>.json rpu/<case>.rpu',
            cm_offline='extracted/cm_offline -m <xml> work/reverse_meta/meta/assets/small.tif out/<case>/<tag>.tif --source-format "rgb bt2020 pq u16 full 64x64 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu [--disable-validation]',
            gdb='gdb -batch -x logs/gdb/<name>.gdb extracted/cm_offline  (watchpoint on 100-nit LUT + JIT breakpoint; scans memory for PQ(0.005)+PQ(100))',
            note='cm_offline replaces the last digit run in the output path with the frame number; all output basenames are pure letters (orig/full/lsix/tsix/old/md).',
        ),
        'cases': {},
        'probe_l1': probes,
        'probe_clamp': clamp,
        'analysis': ana,
    }

    for c in cases.CASES:
        r = dict(
            authored=dict(l1=cases.CASES[c]['l1'], l2=cases.CASES[c]['l2'], md=list(cases.CASES[c]['md'])),
            rpu_codes=dict(
                l1=dict(min_pq=refmeta[c]['full']['codes'][0],
                        avg_pq=refmeta[c]['full']['codes'][1],
                        max_pq=refmeta[c]['full']['codes'][2]),
                l2=refmeta[c]['full']['l2codes'],
                source_codes=refmeta[c]['full']['source_codes'],
            ),
            ref_values=dict(l1=refmeta[c]['full']['l1xml'], l2=refmeta[c]['full']['l2xml'],
                            md=list(refmeta[c]['full']['md'])),
            gen=gen.get(c),
            outputs={}, compare={}, gdb={}, checks={},
        )
        for tag, info in cm.get(c, {}).items():
            r['outputs'][tag] = dict(rc=info['rc'], sha256=info['sha256'],
                                     flags=info['flags'], cmd=info['cmd'])
        for tag, info in gdb.get(c, {}).items():
            r['gdb'][tag] = dict(params=info.get('params'), hits=len(info.get('hits', [])),
                                 why=info.get('why'), rc=info.get('rc'),
                                 l1_expected=info.get('l1_expected'))
        for tag, info in ana.get(c, {}).items():
            if isinstance(info, dict):
                r['checks'][tag] = info
        for k, v in comp.get(c, {}).get('pairs', {}).items():
            r['compare'][k] = v
        out['cases'][c] = r

    out['verdicts'] = {
        'P0-2-1_L1_order_precision': dict(
            verdict='confirmed',
            evidence='L1 XML order min,avg,max maps to codes; RPU JSON key order min_pq,max_pq,avg_pq; idx8-10 == float32(code/4095) with 0 error in all 29 GDB captures; 6-decimal L1 changes output by 0-1 LSB (revNeutral 1 LSB/16 px, revL1B 1 LSB/32 px, revL1A identical).',
        ),
        'P0-2-2_L2_direct': dict(
            verdict='confirmed',
            evidence='revL2 and revL2B: all six L2 CM29Params fields equal the direct formulas with 0.0 error (full-precision reference XML).',
        ),
        'P0-2-3_L2_inverse': dict(
            verdict='confirmed',
            evidence='Reference XML built with the inverse formulas reproduces the direct-formula CM29Params exactly (0.0) for revL2/revL2B (and neutral).',
        ),
        'P0-2-4_source_endpoints_version': dict(
            verdict='confirmed',
            evidence='revNeutral/revMD: sor/c1/c2/c3/targetMid match the formula using code/4095 (ref) and PQ(MD nits) (orig) within 1.2e-7; v2.0.5 vs v5.1.0+L254 2 2 outputs bit-identical for revNeutral/revL1A/revL2/revMD (4/4).',
        ),
        'P0-2-5_cm29params_layout': dict(
            verdict='confirmed_main_refuted_generalization',
            evidence='idx8-10 == raw L1 float32 exactly (0 error); idx5/idx7 == L1 min/max; idx6 == clamp(avg, min+25%*range, min+75%*range); base curve recomputed with idx5-7 matches (target points/sor <=3e-8, c2 <=6.3e-8, c3 <=1.4e-6) while idx8-10 gives target/c3 errors 0.05-1.54 for clamped cases. Refuted sub-claim: the generalisation 「non-neutral L1 implies idx6 != raw avg」 is false; revL1A and revL1E are non-neutral with idx6 == raw avg. Only idx6 is ever adjusted, and only when avg is outside [25%,75%] of the L1 range.',
        ),
        'P0-2-6_orig_vs_rebuilt': dict(
            verdict='confirmed_for_p0_2_cases_refuted_as_general',
            evidence='revL2: orig vs rebuilt max 9 LSB; isolated L2 quantisation max 10 LSB (orig vs refmd), source-endpoint quantisation max 6 LSB (refmd vs full). revL2B: max 75 LSB (L2 quantisation). However, with L1 values outside dovi_tool 2.3.4 clamps, orig vs rebuilt is dominated by clamping (revL1A max 6962, revL1B max 4746), and source-endpoint quantisation can be amplified to 86 LSB for non-neutral L1 (revL1D). The 12-bit-only explanation holds for P0-2 6 cases but is refuted as a general explanation; acceptance recommendation (compare DVTrim vs cm_offline(RPU-rebuilt XML)) remains valid.',
        ),
        'P0-2-7_sourceMid_formula': dict(
            verdict='resolved_by_review',
            evidence='sourceMid = clamp(L1 avg, L1min + 0.25*(L1max-L1min), L1min + 0.75*(L1max-L1min)). Confirmed by 7 RPU cases (upper boundary and interior) and 9/9 successful direct cm_offline L1 probes covering both lower and upper clamps; residual <=3e-8.',
        ),
    }
    out['new_findings'] = [
        'dovi_tool 2.3.4 clamps L1 when generating from XML: v5.1.0 XML is parsed as CM v4.0 (is_cmv4) so min_pq <= 12, avg_pq >= 1229, max_pq >= 2081; v2.0.5 XML (CM v2.9) uses avg_pq >= 819. Probe table in probe_clamp. P0-2 cases were inside the clamps.',
        'L1 12-bit quantisation is not always <=1 LSB: for non-neutral L1 where sourceMid is not clamped, a 1e-4 change in L1 avg can change the output by 23-34 LSB (revL1E 23, revL1F 34).',
        'Source-endpoint quantisation can be amplified by the base-curve solve for non-neutral L1: revL1D orig vs refmd identical (L1 quantisation 0), refmd vs full max 86 LSB.',
        'Base-curve c3 residual is up to ~1.4e-6 (using double target points) / ~3e-6 (using captured float32 target points); the 3x3 solve is ill-conditioned (cond 260-1100), so c3 is sensitive at ~1e-6 per 1e-7 input perturbation. P0-2 tolerance <=2.2e-7 is optimistic for non-neutral L1.',
        'ms_weight: XML -0.2 -> 1638, -1.0 -> 0, 1.5/2.0 -> 4095; clamp [0,4095] confirmed.',
    ]
    out['open_items'] = [
        'L1 missing (defaults) path not retested.',
        'L2 TID28/49 trim semantics not retested.',
        'DVTrim internal implementation not executed (review is cm_offline reference only).',
        'Two direct L1 probes (0.2/0.9/1.0 and 0.3/0.9/1.0) produced no GDB capture: the LUT watchpoint entry was not read for those configs (instrumentation miss, not a mapping failure); the clamp rule is covered by other probes at both bounds.',
        'dovi_tool clamp constants are tool behaviour (confirmed in source); whether they reflect the Dolby spec is not assessed.',
    ]
    json.dump(out, open(os.path.join(ROOT, REV, 'results_p0_2_review.json'), 'w'), indent=1)
    print('wrote results_p0_2_review.json; cases:', len(out['cases']))


if __name__ == '__main__':
    main()
