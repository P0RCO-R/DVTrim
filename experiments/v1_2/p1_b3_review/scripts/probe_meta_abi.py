#!/usr/bin/env python3
"""Independent P1-B3 review probe of the C ABI metadata/warning integration.

Calls the production libdvtrim.so (fresh build in this review directory) via
ctypes and checks:
  * per-frame/aggregate/verbose/none warning events for the whole RPU corpus
    against an independent re-derivation from dovi_tool export JSON;
  * crafted timeline inputs (short/long RPU, no-DM, compressed DM, corrupt
    tail, empty NAL, no-v40);
  * the old dvt_create short-RPU callback and the DEE legacy engine;
  * dvt_create_ex options validation.

Expectations are derived from docs/ALGORITHM.md + V1_2_PLAN.md §10/§15, not
from the repository tests.
"""
from __future__ import annotations

import ctypes as ct
import json
import os
import sys
from pathlib import Path

ROOT = Path("/mnt/data/DV")
REVIEW = ROOT / "work/v1_2/p1_b3_review"
REPO = ROOT / "DVTrim"
LIB = REVIEW / "build_full/runtime/libdvtrim.so"
PROBE = ROOT / "work/v1_2/p1_design_review/probe"
P02 = ROOT / "work/v1_2/p0_2_mapping"
P1B2B = ROOT / "work/v1_2/p1_b2b_meta/out/inputs"
P1BR = ROOT / "work/v1_2/p1_bridge_v2/out/crafted"

L2_WHITELIST = {2081: 1, 2851: 28, 3079: 49}
L8_KNOWN = {1, 28, 49}

PASS = 0
FAIL = 0
FAILURES = []


def check(cond, what, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append(f"{what} :: {detail}")
        print(f"FAIL {what} {detail}")


class WarningEvent(ct.Structure):
    _fields_ = [
        ("code", ct.c_uint32), ("flags", ct.c_uint32),
        ("frame_index", ct.c_uint64), ("frame_end", ct.c_uint64),
        ("tid", ct.c_uint32), ("block_count", ct.c_uint32),
        ("count", ct.c_uint64), ("value0", ct.c_uint64),
        ("value1", ct.c_uint64), ("value2", ct.c_uint64),
        ("message", ct.c_char_p),
    ]


class CreateOpts(ct.Structure):
    _fields_ = [
        ("struct_size", ct.c_uint32), ("engine", ct.c_uint32),
        ("warning_mode", ct.c_uint32), ("reserved", ct.c_uint32 * 5),
    ]


class DvtWarning(ct.Structure):
    _fields_ = [("video_frames", ct.c_uint64), ("rpu_frames", ct.c_uint64),
                ("padded_frames", ct.c_uint64), ("message", ct.c_char_p)]


WARN2 = ct.CFUNCTYPE(None, ct.c_void_p, ct.POINTER(WarningEvent))
WARN1 = ct.CFUNCTYPE(None, ct.c_void_p, ct.POINTER(DvtWarning))

lib = ct.CDLL(str(LIB))
lib.dvt_version.restype = ct.c_char_p
lib.dvt_create.argtypes = [ct.c_char_p, ct.c_uint64, WARN1, ct.c_void_p,
                           ct.POINTER(ct.c_void_p), ct.c_char_p, ct.c_size_t]
lib.dvt_create.restype = ct.c_int
lib.dvt_create_ex.argtypes = [ct.c_char_p, ct.c_uint64, ct.POINTER(CreateOpts), WARN2,
                              ct.c_void_p, ct.POINTER(ct.c_void_p), ct.c_char_p,
                              ct.c_size_t]
lib.dvt_create_ex.restype = ct.c_int
lib.dvt_destroy.argtypes = [ct.c_void_p]
lib.dvt_destroy.restype = None

MODE_AGG, MODE_PF, MODE_VERBOSE, MODE_NONE = 0, 1, 2, 4
ENG_OFF, ENG_DEE = 0, 1


def make_opts(engine=ENG_OFF, mode=MODE_AGG):
    o = CreateOpts()
    o.struct_size = ct.sizeof(CreateOpts)
    o.engine = engine
    o.warning_mode = mode
    return o


def create_ex(path, frames, engine=ENG_OFF, mode=MODE_AGG, opts=None):
    events = []

    @WARN2
    def cb(_u, ev):
        e = ev.contents
        events.append({
            "code": int(e.code), "flags": int(e.flags),
            "frame_index": int(e.frame_index), "frame_end": int(e.frame_end),
            "tid": int(e.tid), "block_count": int(e.block_count),
            "count": int(e.count), "value0": int(e.value0),
            "value1": int(e.value1), "value2": int(e.value2),
            "message": ct.string_at(e.message).decode("utf-8") if e.message else "",
        })

    o = opts if opts is not None else make_opts(engine, mode)
    err = ct.create_string_buffer(1024)
    clip = ct.c_void_p()
    rc = lib.dvt_create_ex(str(path).encode(), frames, ct.byref(o), cb, None,
                           ct.byref(clip), err, 1024)
    return rc, err.value.decode(), clip.value, events


def create_old(path, frames):
    events = []

    @WARN1
    def cb(_u, w):
        x = w.contents
        events.append({"video": int(x.video_frames), "rpu": int(x.rpu_frames),
                       "padded": int(x.padded_frames),
                       "message": ct.string_at(x.message).decode() if x.message else ""})

    err = ct.create_string_buffer(1024)
    clip = ct.c_void_p()
    rc = lib.dvt_create(str(path).encode(), frames, cb, None, ct.byref(clip), err, 1024)
    return rc, err.value.decode(), clip.value, events


def split_nals(data: bytes):
    """Same Annex B split as the reader: 3- or 4-byte start codes, data after."""
    starts = []
    i = 0
    n = len(data)
    while i + 2 < n:
        if data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 1:
            if i > 0 and data[i - 1] == 0:
                starts.append((i - 1, 4))
                i += 3
            else:
                starts.append((i, 3))
                i += 3
        else:
            i += 1
    out = []
    for k, (pos, ln) in enumerate(starts):
        begin = pos + ln
        end = starts[k + 1][0] if k + 1 < len(starts) else n
        out.append(data[begin:end])
    return out


def load_json(name):
    cands = [name]
    if name.startswith("p02_"):
        cands.insert(0, name[len("p02_"):].rsplit("_v", 1)[0])
    for cand in cands:
        for d in (PROBE / "json", P02 / "json"):
            p = d / (cand + ".json")
            if p.is_file():
                x = json.load(open(p))
                return x if isinstance(x, list) else [x]
    raise FileNotFoundError(name)


def blocks(fr):
    dm = fr["vdr_dm_data"]
    out = []
    for m in ("cmv29_metadata", "cmv40_metadata"):
        md = dm.get(m)
        if md:
            out.extend(md["ext_metadata_blocks"])
    return dm, out


def l8_extras(b):
    flags = 0
    if b.get("target_mid_contrast", 2048) != 2048:
        flags |= 1
    if b.get("clip_trim", 2048) != 2048:
        flags |= 2
    if any(b.get(f"saturation_vector_field{i}", 128) != 128 for i in range(6)):
        flags |= 4
    if any(b.get(f"hue_vector_field{i}", 128) != 128 for i in range(6)):
        flags |= 8
    return flags


def expected_events(fr):
    """Independent decision-C event derivation.  Returns list of dicts."""
    dm, bs = blocks(fr)
    if not dm.get("cmv29_metadata") and not dm.get("cmv40_metadata"):
        return []  # no DM: inherited, no metadata warnings
    l2 = [b["Level2"] for b in bs if "Level2" in b]
    l8 = [b["Level8"] for b in bs if "Level8" in b]
    ev = []

    def add(code, tid=0, bc=0, v0=0, flags=0):
        ev.append({"code": code, "tid": tid, "flags": flags, "block_count": bc,
                   "value0": v0})

    if l2:
        unknown = [b for b in l2 if b["target_max_pq"] not in L2_WHITELIST]
        chosen = None
        chosen_target = None
        for target in (2081, 2851, 3079):
            hits = [b for b in l2 if b["target_max_pq"] == target]
            if hits:
                chosen = (L2_WHITELIST[target], hits)
                chosen_target = target
                break
        if chosen:
            tid, hits = chosen
            if len(hits) > 1:
                add(4, tid, len(hits))
            if tid != 1:
                add(2, tid, len(hits))
        else:
            tid = 0
        if unknown:
            add(10, tid, len(unknown), unknown[0]["target_max_pq"])
        if l8:
            add(12)
        for target in (2081, 2851, 3079):
            hits = [b for b in l2 if b["target_max_pq"] == target]
            if chosen and target != chosen_target and len(hits) > 1:
                add(14, L2_WHITELIST[target], len(hits))
    elif l8:
        first = l8[0]["target_display_index"]
        hits = [b for b in l8 if b["target_display_index"] == first]
        if len(l8) > 1:
            add(8, first, len(l8))
        add(6, first, 0)
        if first != 1:
            add(3, first, len(hits))
        if first not in L8_KNOWN:
            add(11, first, len(hits))
        if len(hits) > 1:
            add(5, first, len(hits))
        ex = l8_extras(hits[-1])
        if ex:
            add(9, 0, 0, 0, ex)
        counts = {}
        for b in l8:
            counts[b["target_display_index"]] = counts.get(b["target_display_index"], 0) + 1
        for tid, c in counts.items():
            if tid != first and c > 1:
                add(15, tid, c)
    else:
        add(7)
    ev.sort(key=lambda e: (e["code"], e["tid"], e["flags"], e["block_count"], e["value0"]))
    return ev


def expected_per_frame(json_frames, video_frames):
    active = min(len(json_frames), video_frames)
    out = []
    for fi in range(active):
        for e in expected_events(json_frames[fi]):
            out.append({**e, "frame_index": fi, "frame_end": fi, "count": 1})
    return out


def expected_aggregate(json_frames, video_frames, verbose):
    groups = {}
    for fi in range(min(len(json_frames), video_frames)):
        for e in expected_events(json_frames[fi]):
            if not verbose and e["code"] in (9, 12, 13, 14, 15):
                continue
            key = (e["code"], e["tid"], e["flags"], e["block_count"], e["value0"])
            if key not in groups:
                groups[key] = {**e, "frame_index": fi, "frame_end": fi, "count": 1}
            else:
                groups[key]["frame_end"] = fi
                groups[key]["count"] += 1
    out = list(groups.values())
    out.sort(key=lambda e: (e["frame_index"], e["code"], e["tid"], e["flags"],
                            e["block_count"], e["value0"]))
    return out


def strip_events(evs):
    return [{k: e[k] for k in ("code", "tid", "flags", "block_count", "value0",
                               "frame_index", "frame_end", "count")} for e in evs]


def rpu_for(name):
    if name.startswith("rv_"):
        for sub in ("rpu", "crafted"):
            p = PROBE / sub / (name + ".rpu")
            if p.is_file():
                return p
        raise FileNotFoundError(name)
    case = name[len("p02_"):].rsplit("_v", 1)[0]
    return P02 / "rpu" / (case + ".rpu")


def corpus_names():
    names = sorted(p.stem for p in (PROBE / "rpu").glob("*.rpu"))
    names += sorted(p.stem for p in (PROBE / "crafted").glob("*.rpu"))
    return names


def main():
    print(f"lib={LIB} version={lib.dvt_version().decode()}")

    # ---- corpus: per-frame + verbose, aggregate, verbose aggregate, none ----
    corpus = corpus_names()
    for name in corpus:
        rpu = rpu_for(name)
        nals = split_nals(rpu.read_bytes())
        jf = load_json(name)
        frames = len(nals)
        check(len(jf) == frames, f"{name}: JSON frames == NAL count",
              f"{len(jf)} vs {frames}")

        rc, err, clip, evs = create_ex(rpu, frames, mode=MODE_PF | MODE_VERBOSE)
        if rc != 0:
            check(False, f"{name}: create_ex per-frame+verbose", err)
            continue
        lib.dvt_destroy(clip)
        exp = expected_per_frame(jf, frames)
        check(strip_events(evs) == exp, f"{name}: per-frame+verbose events",
              f"got={strip_events(evs)} exp={exp}")

        rc, err, clip, evs = create_ex(rpu, frames, mode=MODE_AGG)
        if rc != 0:
            check(False, f"{name}: create_ex aggregate", err)
            continue
        lib.dvt_destroy(clip)
        exp = expected_aggregate(jf, frames, verbose=False)
        check(strip_events(evs) == exp, f"{name}: aggregate events",
              f"got={strip_events(evs)} exp={exp}")

        rc, err, clip, evs = create_ex(rpu, frames, mode=MODE_AGG | MODE_VERBOSE)
        lib.dvt_destroy(clip)
        exp = expected_aggregate(jf, frames, verbose=True)
        check(strip_events(evs) == exp, f"{name}: verbose aggregate events",
              f"got={strip_events(evs)} exp={exp}")

        rc, err, clip, evs = create_ex(rpu, frames, mode=MODE_NONE)
        lib.dvt_destroy(clip)
        check(rc == 0 and evs == [], f"{name}: none mode no events", f"{rc} {evs}")

    print(f"corpus checked: {len(corpus)} RPUs")

    # ---- message spot checks on a few corpus cases ----
    rc, err, clip, evs = create_ex(rpu_for("rv_l2_t42_l8_t1"), 1, mode=MODE_AGG)
    lib.dvt_destroy(clip)
    by_code = {e["code"]: e for e in evs}
    check(10 in by_code and "unknown target_max_pq=2112" in by_code[10]["message"] and
          "neutral trim" in by_code[10]["message"], "msg L2_UNKNOWN_TARGET neutral",
          str(by_code.get(10)))
    rc, err, clip, evs = create_ex(rpu_for("rv_l8_t16_only"), 1, mode=MODE_AGG)
    lib.dvt_destroy(clip)
    by_code = {e["code"]: e for e in evs}
    check(11 in by_code and "using its L8 trim" in by_code[11]["message"],
          "msg L8_UNKNOWN_TID uses trim", str(by_code.get(11)))
    check(6 in by_code and by_code[6]["message"].startswith("target 1: frame(s) have no L2 block"),
          "msg L8_FALLBACK", str(by_code.get(6)))
    rc, err, clip, evs = create_ex(rpu_for("rv_l2_t16_t28"), 1, mode=MODE_AGG)
    lib.dvt_destroy(clip)
    by_code = {e["code"]: e for e in evs}
    check(10 in by_code and "using known L2 TID28 trim" in by_code[10]["message"] and
          by_code[10]["tid"] == 28 and by_code[10]["block_count"] == 1,
          "msg L2_UNKNOWN_TARGET known-wins variant", str(by_code.get(10)))

    # ---- short RPU ----
    rv = rpu_for("rv_l8_only")
    rc, err, clip, evs = create_ex(rv, 3, mode=MODE_AGG)
    lib.dvt_destroy(clip)
    short = [e for e in evs if e["code"] == 1]
    check(rc == 0 and len(short) == 1, "short RPU aggregate has one code 1", str(evs))
    check(short and short[0]["frame_index"] == 1 and short[0]["frame_end"] == 2 and
          short[0]["count"] == 2 and short[0]["value0"] == 3 and
          short[0]["value1"] == 1 and short[0]["value2"] == 2,
          "short RPU fields", str(short))
    check(short and short[0]["message"] ==
          "RPU shorter than video: video frames=3, RPU frames=1, padded frames=2",
          "short RPU message", str(short))
    # per-frame mode: SHORT_RPU is one clip-level event, not one per frame.
    rc, err, clip, evs = create_ex(rv, 3, mode=MODE_PF)
    lib.dvt_destroy(clip)
    short = [e for e in evs if e["code"] == 1]
    check(len(short) == 1 and short[0]["frame_index"] == 1 and
          short[0]["frame_end"] == 2 and short[0]["count"] == 2,
          "short RPU per-frame is clip-level", str(evs))
    # none suppresses SHORT_RPU.
    rc, err, clip, evs = create_ex(rv, 3, mode=MODE_NONE)
    lib.dvt_destroy(clip)
    check(rc == 0 and evs == [], "none suppresses SHORT_RPU", str(evs))
    # long RPU tail: video=1 of a 2-NAL RPU -> no short, tail ignored.
    rv2 = rpu_for("rv_shot2_l8_t28")
    rc, err, clip, evs = create_ex(rv2, 1, mode=MODE_AGG)
    lib.dvt_destroy(clip)
    check(rc == 0 and not [e for e in evs if e["code"] == 1],
          "long RPU no short warning", str(evs))

    # ---- old dvt_create callback: short RPU only ----
    rc, err, clip, evs = create_old(rv, 3)
    if clip:
        lib.dvt_destroy(clip)
    check(rc == 0 and len(evs) == 1, "dvt_create old callback one event", f"{rc} {err} {evs}")
    check(evs and evs[0]["video"] == 3 and evs[0]["rpu"] == 1 and evs[0]["padded"] == 2 and
          evs[0]["message"] ==
          "RPU shorter than video: video frames=3, RPU frames=1, padded frames=2",
          "dvt_create old callback fields", str(evs))
    # metadata warnings never go through the old callback
    rc, err, clip, evs = create_old(rpu_for("rv_l2_t42_l8_t1"), 1)
    if clip:
        lib.dvt_destroy(clip)
    check(rc == 0 and evs == [], "dvt_create old callback no metadata warnings", str(evs))
    # dvt_create defaults to cm_offline: a non-2081-only RPU is accepted (DEE rejects).
    rc, err, clip, evs = create_old(rpu_for("rv_l8_only"), 1)
    if clip:
        lib.dvt_destroy(clip)
    check(rc == 0, "dvt_create accepts L8-only RPU (cm_offline default)", err)

    # ---- DEE legacy engine through dvt_create_ex ----
    rc, err, clip, evs = create_ex(rpu_for("rv_l2_allfields"), 1, engine=ENG_DEE,
                                   mode=MODE_PF | MODE_VERBOSE)
    check(rc == 0 and evs == [], "DEE: accepted RPU, no metadata events", f"{rc} {err} {evs}")
    if clip:
        lib.dvt_destroy(clip)
    # DEE short RPU: only SHORT_RPU, one clip-level event even in per-frame mode.
    rc, err, clip, evs = create_ex(rpu_for("rv_l2_allfields"), 3, engine=ENG_DEE,
                                   mode=MODE_PF | MODE_VERBOSE)
    check(rc == 0 and len(evs) == 1 and evs[0]["code"] == 1 and
          evs[0]["frame_index"] == 1 and evs[0]["frame_end"] == 2 and
          evs[0]["count"] == 2 and evs[0]["value0"] == 3 and
          evs[0]["value1"] == 1 and evs[0]["value2"] == 2,
          "DEE short RPU event only", f"{rc} {err} {evs}")
    if clip:
        lib.dvt_destroy(clip)
    rc, err, clip, evs = create_ex(rpu_for("rv_l2_allfields"), 3, engine=ENG_DEE,
                                   mode=MODE_NONE)
    check(rc == 0 and evs == [], "DEE none suppresses short RPU", f"{rc} {err} {evs}")
    if clip:
        lib.dvt_destroy(clip)
    # DEE legacy policy: no 2081 -> error; duplicate 2081 -> error (crafted RPU).
    for name, why in (("rv_l8_only", "no 2081"), ("rv_l2_only_t28", "no 2081"),
                      ("rv_l2_t42_l8_t1", "no 2081"), ("rv_dup_l2_2081", "duplicate 2081")):
        rc, err, clip, evs = create_ex(rpu_for(name), 1, engine=ENG_DEE)
        check(rc == 2 and clip is None and err.startswith("dvt_create_ex: "),
              f"DEE rejects {name} ({why})", f"rc={rc} err={err}")
        if clip:
            lib.dvt_destroy(clip)
    # DEE accepts duplicate-free 2081 and T28/T49 alongside T1.
    rc, err, clip, evs = create_ex(rpu_for("rv_l2_order_t49_t28_t1"), 1, engine=ENG_DEE)
    check(rc == 0, "DEE accepts T1+T28+T49 RPU", err)
    if clip:
        lib.dvt_destroy(clip)

    # ---- crafted timeline inputs ----
    def crafted(path, frames, mode=MODE_PF | MODE_VERBOSE, engine=ENG_OFF):
        rc, err, clip, evs = create_ex(path, frames, engine=engine, mode=mode)
        if clip:
            lib.dvt_destroy(clip)
        return rc, err, evs

    # no-DM first, compressed first
    rc, err, evs = crafted(P1B2B / "no_dm_first.rpu", 1)
    check(rc == 2 and err ==
          "dvt_create_ex: RPU frame 0: no DM metadata and no previous frame to inherit",
          "crafted no-DM first error", f"{rc} {err}")
    rc, err, evs = crafted(P1B2B / "compressed_first.rpu", 1)
    check(rc == 2 and err ==
          "dvt_create_ex: RPU frame 0: compressed DM has no previous base metadata to inherit",
          "crafted compressed first error", f"{rc} {err}")
    # empty NAL first
    rc, err, evs = crafted(P1B2B / "empty_nal_first.rpu", 2)
    check(rc == 2 and err == "dvt_create_ex: RPU frame 0: empty NAL",
          "crafted empty NAL error", f"{rc} {err}")
    # corrupt tail: active prefix 2 errors; active prefix 1 ignores the tail.
    rc, err, evs = crafted(P1B2B / "corrupt_tail.rpu", 2)
    check(rc == 2 and err.startswith("dvt_create_ex: RPU frame 1: parse error: "),
          "crafted corrupt tail active error", f"{rc} {err}")
    rc, err, evs = crafted(P1B2B / "corrupt_tail.rpu", 1)
    check(rc == 0 and evs == [], "crafted corrupt tail ignored when outside prefix",
          f"{rc} {err} {evs}")

    # concat_l2_plus_no_dm: frame1 no-DM inherits L2 T1 0.4 and L5.
    rc, err, evs = crafted(P1B2B / "concat_l2_plus_no_dm.rpu", 2)
    check(rc == 0 and strip_events(evs) ==
          [{"code": 13, "tid": 0, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1}],
          "concat_l2_plus_no_dm events", f"{rc} {err} {strip_events(evs)}")
    # concat_l8_plus_no_dm: frame0 L8_FALLBACK T1; frame1 no-DM only.
    rc, err, evs = crafted(P1B2B / "concat_l8_plus_no_dm.rpu", 2)
    exp = [{"code": 6, "tid": 1, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 0, "frame_end": 0, "count": 1},
           {"code": 13, "tid": 0, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1}]
    check(rc == 0 and strip_events(evs) == exp, "concat_l8_plus_no_dm events",
          f"{rc} {err} {strip_events(evs)}")
    # concat_l2_plus_compressed: frame1 compressed T28 + L8 -> T28 fallback, L8 ignored.
    rc, err, evs = crafted(P1B2B / "concat_l2_plus_compressed.rpu", 2)
    exp = [{"code": 2, "tid": 28, "flags": 0, "block_count": 1, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1},
           {"code": 12, "tid": 0, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1}]
    check(rc == 0 and strip_events(evs) == exp, "concat_l2_plus_compressed events",
          f"{rc} {err} {strip_events(evs)}")
    # concat_l8_plus_compressed: frame0 L8 T1; frame1 T28+L8 -> fallback+ignored.
    rc, err, evs = crafted(P1B2B / "concat_l8_plus_compressed.rpu", 2)
    exp = [{"code": 6, "tid": 1, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 0, "frame_end": 0, "count": 1},
           {"code": 2, "tid": 28, "flags": 0, "block_count": 1, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1},
           {"code": 12, "tid": 0, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1}]
    check(rc == 0 and strip_events(evs) == exp, "concat_l8_plus_compressed events",
          f"{rc} {err} {strip_events(evs)}")
    # no_dm_tail: 2 L8-T28 frames + no-DM.
    # frames=2 -> tail ignored, no NO_DM_INHERIT, no short.
    rc, err, evs = crafted(P1B2B / "no_dm_tail.rpu", 2)
    exp = [{"code": 3, "tid": 28, "flags": 0, "block_count": 1, "value0": 0,
            "frame_index": 0, "frame_end": 0, "count": 1},
           {"code": 6, "tid": 28, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 0, "frame_end": 0, "count": 1},
           {"code": 3, "tid": 28, "flags": 0, "block_count": 1, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1},
           {"code": 6, "tid": 28, "flags": 0, "block_count": 0, "value0": 0,
            "frame_index": 1, "frame_end": 1, "count": 1}]
    check(rc == 0 and strip_events(evs) == exp, "no_dm_tail frames=2 events",
          f"{rc} {err} {strip_events(evs)}")
    # frames=3 -> frame2 inherits; verbose NO_DM_INHERIT.
    rc, err, evs = crafted(P1B2B / "no_dm_tail.rpu", 3)
    exp.append({"code": 13, "tid": 0, "flags": 0, "block_count": 0, "value0": 0,
                "frame_index": 2, "frame_end": 2, "count": 1})
    check(rc == 0 and strip_events(evs) == exp, "no_dm_tail frames=3 events",
          f"{rc} {err} {strip_events(evs)}")
    # frames=4 -> frame2 inherits + frame3 padded SHORT_RPU.
    rc, err, evs = crafted(P1B2B / "no_dm_tail.rpu", 4)
    exp2 = [dict(e) for e in exp]
    exp2.append({"code": 1, "tid": 0, "flags": 0, "block_count": 0, "value0": 4,
                 "frame_index": 3, "frame_end": 3, "count": 1,
                 "value1": 3, "value2": 1})
    # per-frame mode SHORT_RPU count = padded frames = 1; frame_index=3, frame_end=3.
    got = strip_events(evs)
    check(rc == 0 and len(got) == len(exp2), "no_dm_tail frames=4 event count",
          f"{rc} {err} {got}")
    check(any(e["code"] == 1 and e["value0"] == 4 and e["value1"] == 3 and
              e["value2"] == 1 and e["count"] == 1 and e["frame_index"] == 3
              for e in evs), "no_dm_tail frames=4 short event", str(evs))
    # no_v40: L2 allfields only, no warnings.
    rc, err, evs = crafted(P1B2B / "no_v40.rpu", 1)
    check(rc == 0 and evs == [], "no_v40 no events", f"{rc} {err} {evs}")

    # ---- opts validation ----
    err = ct.create_string_buffer(1024)
    clip = ct.c_void_p()
    o = make_opts()
    o.struct_size = 16
    rc = lib.dvt_create_ex(str(rv).encode(), 1, ct.byref(o), WARN2(0), None,
                           ct.byref(clip), err, 1024)
    check(rc == 1 and "struct_size" in err.value.decode(), "opts small struct_size",
          f"{rc} {err.value}")
    o = make_opts(engine=7)
    rc = lib.dvt_create_ex(str(rv).encode(), 1, ct.byref(o), WARN2(0), None,
                           ct.byref(clip), err, 1024)
    check(rc == 1 and "unknown engine" in err.value.decode(), "opts unknown engine",
          f"{rc} {err.value}")
    o = make_opts()
    o.reserved[2] = 1
    rc = lib.dvt_create_ex(str(rv).encode(), 1, ct.byref(o), WARN2(0), None,
                           ct.byref(clip), err, 1024)
    check(rc == 1 and "reserved" in err.value.decode(), "opts reserved nonzero",
          f"{rc} {err.value}")
    o = make_opts(mode=8)
    rc = lib.dvt_create_ex(str(rv).encode(), 1, ct.byref(o), WARN2(0), None,
                           ct.byref(clip), err, 1024)
    check(rc == 1 and "warning_mode" in err.value.decode(), "opts unknown mode bits",
          f"{rc} {err.value}")
    o = make_opts(mode=MODE_PF | MODE_NONE)
    rc = lib.dvt_create_ex(str(rv).encode(), 1, ct.byref(o), WARN2(0), None,
                           ct.byref(clip), err, 1024)
    check(rc == 1 and "mutually exclusive" in err.value.decode(),
          "opts per-frame+none rejected", f"{rc} {err.value}")
    # larger struct_size is forward-compatible and accepted
    o = make_opts()
    o.struct_size = 64
    rc = lib.dvt_create_ex(str(rv).encode(), 1, ct.byref(o), WARN2(0), None,
                           ct.byref(clip), err, 1024)
    check(rc == 0, "opts larger struct_size accepted", f"{rc} {err.value}")
    if clip:
        lib.dvt_destroy(clip)
    # NULL opts -> cm_offline aggregate
    clip = ct.c_void_p()
    rc = lib.dvt_create_ex(str(rv).encode(), 1, None, WARN2(0), None, ct.byref(clip),
                           err, 1024)
    check(rc == 0, "opts NULL accepted", f"{rc} {err.value}")
    if clip:
        lib.dvt_destroy(clip)
    # error prefix and argument errors
    rc, err, clip, evs = create_ex(str(rv).encode(), 0)
    check(rc == 1 and err.startswith("dvt_create_ex: video_frames must be greater than zero"),
          "video_frames=0 rejected", f"{rc} {err}")
    rc, err, clip, evs = create_ex(b"/nonexistent/x.rpu", 1)
    check(rc == 2 and err.startswith("dvt_create_ex: "), "missing file error",
          f"{rc} {err}")

    print(f"\nprobe_meta_abi: {PASS} passed, {FAIL} failed")
    for f in FAILURES:
        print("  failed:", f)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
