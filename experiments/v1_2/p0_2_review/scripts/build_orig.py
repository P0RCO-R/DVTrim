#!/usr/bin/env python3
"""Build the original (authored) v5.1.0+L254 2 2 XMLs for the review cases."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cases
import xmlbuild

ROOT = os.path.dirname(HERE)


def main():
    outdir = os.path.join(ROOT, 'xml', 'orig')
    os.makedirs(outdir, exist_ok=True)
    for name, c in cases.CASES.items():
        text = xmlbuild.v510(c['l1'], c['l2'], c['md'], minimal=False)
        p = os.path.join(outdir, name + '.xml')
        open(p, 'w').write(text)
        print('wrote', p)


if __name__ == '__main__':
    main()
