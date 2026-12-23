#!/usr/bin/env python3
import json, math, numpy as np

ROOT = __file__.rsplit('/',2)[0]
def load(p): return json.load(open(ROOT+'/'+p))

def main():
    out = {}
    out['probe_rule_agreement'] = load('data/probe_analysis.json')['agree']
    out['probe_total_channels'] = load('data/probe_analysis.json')['total']
    sc = load('data/scan_full_analysis.json')
    out['scan'] = sc['per_channel']
    out['scan_flips_true_vs_jit'] = sc['flips_true_vs_jit']
    out['scan_nearest'] = sc['nearest_threshold_neighbours']
    out['thresholds_f32'] = sc['thresholds_f32']
    out['fallback_change_impact'] = {
        'probe_max_z_reverse_minus_z0': load('data/probe_analysis.json')['max_reverse_minus_z0'],
        'implied_max_dI_via_s04': 0.0010742187732830644*0.4*load('data/probe_analysis.json')['max_reverse_minus_z0'],
    }
    json.dump(out, open(ROOT+'/data/summary_findings.json','w'), indent=1)
    print(json.dumps(out, indent=1)[:4000])

if __name__=='__main__':
    main()
