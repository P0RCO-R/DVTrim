#!/usr/bin/env python3
"""Probe DVTrim 1.2.0 C ABI behaviour for the P1-B3c test updates."""
import ctypes as ct, hashlib, json, sys
from pathlib import Path
import numpy as np

ROOT = Path('/mnt/data/DV/DVTrim')
LIB = Path('/mnt/data/DV/work/v1_2/p1_b3c/build/runtime/libdvtrim.so')
ASSETS = Path('/mnt/data/DVTrim/dee_renderer_cm29/assets')
DATA = ROOT / 'tests/native/data/rpu'

lib = ct.CDLL(str(LIB))
P16 = ct.POINTER(ct.c_uint16)

class Warning(ct.Structure):
    _fields_ = [('video_frames', ct.c_uint64), ('rpu_frames', ct.c_uint64),
                ('padded_frames', ct.c_uint64), ('message', ct.c_char_p)]
class Event(ct.Structure):
    _fields_ = [('code', ct.c_uint32), ('flags', ct.c_uint32),
                ('frame_index', ct.c_uint64), ('frame_end', ct.c_uint64),
                ('tid', ct.c_uint32), ('block_count', ct.c_uint32),
                ('count', ct.c_uint64), ('value0', ct.c_uint64),
                ('value1', ct.c_uint64), ('value2', ct.c_uint64),
                ('message', ct.c_char_p)]
class Opts(ct.Structure):
    _fields_ = [('struct_size', ct.c_uint32), ('engine', ct.c_uint32),
                ('warning_mode', ct.c_uint32), ('reserved', ct.c_uint32 * 5)]
class Frame(ct.Structure):
    _fields_ = [('y', P16), ('u', P16), ('v', P16),
                ('y_stride', ct.c_size_t), ('u_stride', ct.c_size_t), ('v_stride', ct.c_size_t)]
WARN = ct.CFUNCTYPE(None, ct.c_void_p, ct.POINTER(Warning))
WARN2 = ct.CFUNCTYPE(None, ct.c_void_p, ct.POINTER(Event))
lib.dvt_version.restype = ct.c_char_p
lib.dvt_create.argtypes = [ct.c_char_p, ct.c_uint64, WARN, ct.c_void_p, ct.POINTER(ct.c_void_p), ct.c_char_p, ct.c_size_t]
lib.dvt_create.restype = ct.c_int
lib.dvt_create_ex.argtypes = [ct.c_char_p, ct.c_uint64, ct.POINTER(Opts), WARN2, ct.c_void_p, ct.POINTER(ct.c_void_p), ct.c_char_p, ct.c_size_t]
lib.dvt_create_ex.restype = ct.c_int
lib.dvt_destroy.argtypes = [ct.c_void_p]; lib.dvt_destroy.restype = None
lib.dvt_render.argtypes = [ct.c_void_p, ct.c_uint64, ct.c_uint32, ct.c_uint32, ct.POINTER(Frame), ct.POINTER(Frame), ct.c_void_p, ct.c_char_p, ct.c_size_t]
lib.dvt_render.restype = ct.c_int

def create_ex(path, frames, engine=0, mode=0, want_events=False):
    events = []
    if want_events:
        @WARN2
        def cb(_u, ev):
            e = ev.contents
            events.append(dict(code=int(e.code), flags=int(e.flags), frame_index=int(e.frame_index),
                               frame_end=int(e.frame_end), tid=int(e.tid), block_count=int(e.block_count),
                               count=int(e.count), value0=int(e.value0), value1=int(e.value1),
                               value2=int(e.value2),
                               message=(ct.string_at(e.message).decode('utf-8','replace') if e.message else None)))
        w = cb
    else:
        w = WARN2()
    o = Opts(); o.struct_size = ct.sizeof(Opts); o.engine = engine; o.warning_mode = mode
    clip = ct.c_void_p(); err = ct.create_string_buffer(1024)
    rc = lib.dvt_create_ex(str(path).encode(), frames, ct.byref(o), w, None, ct.byref(clip), err, 1024)
    return rc, err.value.decode('utf-8','replace'), clip.value, events

def render(clip, Y, U, V, kernel=None):
    Y = np.ascontiguousarray(Y, np.uint16); U = np.ascontiguousarray(U, np.uint16); V = np.ascontiguousarray(V, np.uint16)
    h, w = Y.shape
    OY = np.zeros((h, w), np.uint16); OU = np.zeros((h//2, w//2), np.uint16); OV = np.zeros((h//2, w//2), np.uint16)
    fin = Frame(Y.ctypes.data_as(P16), U.ctypes.data_as(P16), V.ctypes.data_as(P16), Y.strides[0], U.strides[0], V.strides[0])
    fout = Frame(OY.ctypes.data_as(P16), OU.ctypes.data_as(P16), OV.ctypes.data_as(P16), OY.strides[0], OU.strides[0], OV.strides[0])
    ro = None
    if kernel is not None:
        class RO(ct.Structure): _fields_ = [('kernel', ct.c_uint32), ('reserved', ct.c_uint32*3)]
        r = RO(); r.kernel = kernel; ro = ct.byref(r)
    err = ct.create_string_buffer(1024)
    rc = lib.dvt_render(clip, 0, w, h, ct.byref(fin), ct.byref(fout), ro, err, 1024)
    return rc, err.value.decode(), OY, OU, OV

def md5_10bit(planes):
    h = hashlib.md5()
    for p in planes:
        h.update((p >> 6).astype('<u2').tobytes())
    return h.hexdigest()

out = {}
print('version', lib.dvt_version())
print('sizeof Event', ct.sizeof(Event), 'Opts', ct.sizeof(Opts))

# colorpatches: offline vs DEE
W, H = 1920, 1080
raw = (ASSETS/'colorpatches.yuv').read_bytes()
a = np.frombuffer(raw, dtype='<u2'); n = W*H; m = (W//2)*(H//2)
Y = (a[:n].reshape(H, W).astype(np.uint16) << 2)
U = (a[n:n+m].reshape(H//2, W//2).astype(np.uint16) << 2)
V = (a[n+m:].reshape(H//2, W//2).astype(np.uint16) << 2)
for engine, name in ((0,'cm_offline'),(1,'dee')):
    rc, err, clip, _ = create_ex(ASSETS/'rpu_l2_neutral.bin', 1, engine)
    rc2, err2, OY, OU, OV = render(clip, Y, U, V)
    lib.dvt_destroy(clip)
    md = md5_10bit((OY,OU,OV))
    out['colorpatches_'+name] = {'create_rc': rc, 'render_rc': rc2, 'md5': md, 'err': err, 'err2': err2}
    print(name, 'colorpatches md5', md, 'rc', rc, rc2)

# p3 vs neutral, offline and DEE
rng = np.random.default_rng(7)
Yt = rng.integers(0, 4096, (12, 16), dtype=np.uint16); Ut = rng.integers(0, 4096, (6, 8), dtype=np.uint16); Vt = rng.integers(0, 4096, (6, 8), dtype=np.uint16)
for engine, name in ((0,'cm_offline'),(1,'dee')):
    hs = {}
    for rp in ('rpu_l2_neutral.bin','rpu_l2.bin','rpu_p3.bin','rpu_extra_l1.bin'):
        rc, err, clip, _ = create_ex(ASSETS/rp, 2, engine)
        if rc: hs[rp] = ('rc', rc, err); continue
        rc2, e2, OY, OU, OV = render(clip, Yt, Ut, Vt)
        hs[rp] = hashlib.md5(b''.join(p.tobytes() for p in (OY,OU,OV))).hexdigest()
        lib.dvt_destroy(clip)
    print(name, 'asset hashes', hs)
    out['assets_'+name] = hs

# warning modes on repo RPUs
for rpu, frames in (('rv_l8_order_t49_t28_t1', 1), ('rv_shot2_l8_t28', 2), ('rv_l2_t42_l8_t1', 1), ('rv_l2_allfields', 1)):
    p = DATA/(rpu+'.rpu')
    print('===', rpu)
    for mode, mname in ((0,'aggregate'),(1,'per_frame'),(2,'verbose'),(4,'none')):
        rc, err, clip, evs = create_ex(p, frames, 0, mode, True)
        print(' ', mname, 'rc', rc, 'err', err, 'events', [(e['code'], e['frame_index'], e['frame_end'], e['count'], e['tid'], e['block_count'], e['value0'], e['value1'], e['value2']) for e in evs])
        if clip: lib.dvt_destroy(clip)
        out[f'warn_{rpu}_{mname}'] = {'rc': rc, 'err': err, 'events': evs}
    rc, err, clip, evs = create_ex(p, frames, 1, 0, True)
    print('  dee aggregate rc', rc, 'err', err, 'events', [(e['code'], e['value0'], e['value1'], e['value2']) for e in evs])
    if clip: lib.dvt_destroy(clip)
    out[f'warn_{rpu}_dee'] = {'rc': rc, 'err': err, 'events': evs}

# old dvt_create callback: metadata not delivered; short RPU delivered
recs = []
@WARN
def oldcb(_u, w):
    ww = w.contents
    recs.append((int(ww.video_frames), int(ww.rpu_frames), int(ww.padded_frames), ct.string_at(ww.message).decode() if ww.message else None))
clip = ct.c_void_p(); err = ct.create_string_buffer(1024)
rc = lib.dvt_create(str(DATA/'rv_l8_order_t49_t28_t1.rpu').encode(), 1, oldcb, None, ct.byref(clip), err, 1024)
print('old dvt_create on L8-only: rc', rc, 'err', err.value, 'records', recs)
if clip.value: lib.dvt_destroy(clip)
recs.clear()
clip = ct.c_void_p()
rc = lib.dvt_create(str(DATA/'rv_shot2_l8_t28.rpu').encode(), 5, oldcb, None, ct.byref(clip), err, 1024)
print('old dvt_create short RPU: rc', rc, 'err', err.value, 'records', recs)
out['old_create'] = {'rc': rc, 'records': recs}
if clip.value: lib.dvt_destroy(clip)

# short RPU through create_ex: event fields
rc, err, clip, evs = create_ex(DATA/'rv_shot2_l8_t28.rpu', 5, 0, 0, True)
print('short rpu aggregate events', [(e['code'], e['frame_index'], e['frame_end'], e['count'], e['value0'], e['value1'], e['value2'], e['message']) for e in evs])
out['short_rpu_events'] = evs
if clip: lib.dvt_destroy(clip)
rc, err, clip, evs = create_ex(DATA/'rv_shot2_l8_t28.rpu', 5, 0, 1, True)
print('short rpu per_frame events', [(e['code'], e['frame_index'], e['frame_end'], e['count'], e['value0'], e['value1'], e['value2']) for e in evs])
if clip: lib.dvt_destroy(clip)

# opts validation
for label, mutate in (
    ('struct_size small', lambda o: setattr(o, 'struct_size', 4)),
    ('unknown engine', lambda o: setattr(o, 'engine', 2)),
    ('unknown mode bit', lambda o: setattr(o, 'warning_mode', 8)),
    ('per_frame+none', lambda o: setattr(o, 'warning_mode', 5)),
    ('reserved', lambda o: o.reserved.__setitem__(0, 1)),
):
    o = Opts(); o.struct_size = ct.sizeof(Opts); mutate(o)
    clip = ct.c_void_p(); err = ct.create_string_buffer(1024)
    rc = lib.dvt_create_ex(str(ASSETS/'rpu_l2_neutral.bin').encode(), 1, ct.byref(o), WARN2(), None, ct.byref(clip), err, 1024)
    print('opts', label, 'rc', rc, 'err', err.value.decode())
    out['opts_'+label] = {'rc': rc, 'err': err.value.decode()}

# kernel default vs scalar on offline
rc, err, clip, _ = create_ex(ASSETS/'rpu_l2.bin', 2, 0)
for k in (None, 0):
    rc2, e2, OY, OU, OV = render(clip, Yt, Ut, Vt, k)
    print('kernel', k, 'rc', rc2, 'md5', hashlib.md5(b''.join(p.tobytes() for p in (OY,OU,OV))).hexdigest())
lib.dvt_destroy(clip)

json.dump(out, open('/mnt/data/DV/work/v1_2/p1_b3c/probe_1_2.json','w'), indent=1)
