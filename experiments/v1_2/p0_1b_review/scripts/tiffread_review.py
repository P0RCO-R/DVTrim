#!/usr/bin/env python3
"""Independent minimal reader for uncompressed 16-bit RGB baseline TIFFs.

Written for this review; does not import the P0-1a/P0-1b TIFF helpers.
Supports one or more strips. Returns a (h, w, 3) uint16 numpy array.
"""
import struct

import numpy as np


def read_rgb16(path):
    with open(path, 'rb') as f:
        buf = f.read()
    if buf[:4] != b'II*\x00':
        raise ValueError('not a little-endian classic TIFF: %s' % path)
    ifd = struct.unpack_from('<I', buf, 4)[0]
    n = struct.unpack_from('<H', buf, ifd)[0]
    tags = {}
    for i in range(n):
        off = ifd + 2 + 12 * i
        tag, typ, cnt, val = struct.unpack_from('<HHII', buf, off)
        tags[tag] = (typ, cnt, val)
    w = tags[256][2]
    h = tags[257][2]

    def values(tag):
        typ, cnt, val = tags[tag]
        if cnt == 1:
            return [val & 0xFFFF] if typ == 3 else [val]
        if typ == 3:
            return list(struct.unpack_from('<%dH' % cnt, buf, val))
        if typ == 4:
            return list(struct.unpack_from('<%dI' % cnt, buf, val))
        raise ValueError('unsupported TIFF field type %s' % typ)

    bps = values(258)
    spp = values(277)[0]
    if any(b != 16 for b in bps) or spp != 3:
        raise ValueError('expected 16-bit RGB, got bps=%s spp=%s' % (bps, spp))
    strip_off_tag, strip_cnt_tag = tags[273], tags[279]
    nstrip = strip_off_tag[1]
    if nstrip == 1:
        return np.frombuffer(buf, dtype='<u2', count=w * h * 3,
                             offset=strip_off_tag[2]).reshape(h, w, 3).astype(np.uint16)
    offs = struct.unpack_from('<%dI' % nstrip, buf, strip_off_tag[2])
    cnts = struct.unpack_from('<%dI' % nstrip, buf, strip_cnt_tag[2])
    parts = [np.frombuffer(buf, dtype='<u2', count=c // 2, offset=o)
             for o, c in zip(offs, cnts)]
    return np.concatenate(parts).reshape(h, w, 3).astype(np.uint16)
