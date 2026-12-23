#!/usr/bin/env python3
"""P0-1b supplementary discriminating runs (work dir only)."""
import hashlib, json, os, subprocess, time
from concurrent.futures import ThreadPoolExecutor

ROOT = '/mnt/data/DV'
WORK = os.path.join(ROOT, 'work/v1_2/p0_1_l2l8')
CM = os.path.join(ROOT, 'extracted/cm_offline')
SRC_FMT = 'rgb bt2020 pq u16 full 64x64 24fps'
OUT_FMT = 'rgb bt709 gamma_bt1886 u16 full 64x64 24fps'
BASE_FLAGS = ['--targ', '1', '--disable-gpu', '--disable-validation']
SUPP = ['suppRef02', 'suppX', 'suppY', 'suppZ', 'suppT49', 'suppL2T49']
TIMEOUT = 180


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def parse_log(log):
    keys = []
    for line in open(log, errors='replace'):
        if any(k in line for k in ('Content Mapping Algorithm:', 'Target:',
                                   'Metadata Validation', 'ERROR', 'FAIL',
                                   'Wrote frame', 'Finished writing frames',
                                   'WARN cm_offline/Validator', 'validation')):
            keys.append(line.rstrip('\n'))
    return keys


def run(spec):
    case, xml, flags = spec
    inp = 'work/v1_2/p0_1_l2l8/input/small.tif'
    out = 'work/v1_2/p0_1_l2l8/out/%s.tif' % case
    log = os.path.join(WORK, 'logs', case + '.log')
    op = os.path.join(ROOT, out)
    if os.path.exists(op):
        os.remove(op)
    cmd = [CM, '-m', xml, inp, out,
           '--source-format', SRC_FMT, '--output-format', OUT_FMT] + flags
    t0 = time.time()
    with open(log, 'w') as f:
        f.write('# cmd (cwd=%s): %s\n' % (ROOT, ' '.join(cmd)))
        try:
            r = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, timeout=TIMEOUT)
            rc = r.returncode
        except subprocess.TimeoutExpired:
            rc = None
            f.write('\n# TIMEOUT\n')
    return {
        'case': case, 'xml': xml, 'flags': flags,
        'cmd': cmd, 'exit_code': rc, 'elapsed_s': round(time.time() - t0, 2),
        'output': out, 'output_exists': os.path.exists(op),
        'output_size': os.path.getsize(op) if os.path.exists(op) else None,
        'output_sha256': sha256(op) if os.path.exists(op) else None,
        'xml_sha256': sha256(os.path.join(ROOT, xml)),
        'log': 'logs/%s.log' % case,
        'log_key_lines': parse_log(log),
    }


def main():
    specs = [(c, 'work/v1_2/p0_1_l2l8/xml/%s.xml' % c, BASE_FLAGS) for c in SUPP]
    # validation-enabled duplicate-L2 run (flags differ from F1; recorded explicitly)
    specs.append(('papa_noval', 'work/v1_2/p0_1_l2l8/xml/papa.xml', ['--targ', '1', '--disable-gpu']))
    res = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(run, specs):
            print('%-11s rc=%s out=%s %.1fs' % (r['case'], r['exit_code'], r['output_exists'], r['elapsed_s']), flush=True)
            res.append(r)
    with open(os.path.join(WORK, 'results_supp_raw.json'), 'w') as f:
        json.dump(res, f, indent=2)
    print('wrote results_supp_raw.json')


if __name__ == '__main__':
    main()
