#!/usr/bin/env python3
"""Minimal uncompressed 16-bit RGB TIFF reader (single or multi-strip).

Only used to compare cm_offline outputs; cm_offline writes baseline TIFFs.
"""
import struct
import numpy as np


def read_rgb16(path):
    with open(path, 'rb') as f:
        buf = f.read()
    assert buf[:4] == b'II*\x00', 'not a little-endian classic TIFF'
    ifd_off = struct.unpack('<I', buf[4:8])[0]
    n = struct.unpack('<H', buf[ifd_off:ifd_off + 2])[0]
    tags = {}
    for i in range(n):
        o = ifd_off + 2 + i * 12
        tag, typ, count, val = struct.unpack('<HHII', buf[o:o + 12])
        tags[tag] = (typ, count, val)
    w = tags[256][2]
    h = tags[257][2]
    offs = tags[273][2]
    cnts = tags[279][2]
    nstrip = tags[273][1]
    if nstrip == 1:
        return np.frombuffer(buf, dtype='<u2', count=w * h * 3, offset=offs).reshape(h, w, 3).copy()
    off_arr = struct.unpack('<%dI' % nstrip, buf[offs:offs + 4 * nstrip])
    cnt_arr = struct.unpack('<%dI' % nstrip, buf[cnts:cnts + 4 * nstrip])
    chunks = [np.frombuffer(buf, dtype='<u2', count=c // 2, offset=o) for o, c in zip(off_arr, cnt_arr)]
    return np.concatenate(chunks).reshape(h, w, 3).copy()
