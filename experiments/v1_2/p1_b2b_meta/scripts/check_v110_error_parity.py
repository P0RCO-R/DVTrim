#!/usr/bin/env python3
"""Compare the P1-B2b prototype error/warning behaviour with the 1.1.0 library.

The 1.1.0 runtime (`DVTrim/build/v110-runtime/libdvtrim.so`, read-only) is
called through ctypes.  Checks:
  * error texts for the error cases that 1.1.0 also rejects (parse/CRC, empty
    NAL, first frame without DM, compressed DM without previous frame);
  * success parity for frames that both accept (L2 T1/T28/T49 whitelist);
  * short-RPU warning payload parity;
  * the intentional policy differences (duplicate 2081, no 2081, L8-only,
    non-{1,28,49} targets) that decision C changes in 1.2.0.
Writes out/v110_error_parity.json.
"""
import ctypes
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
P1REV = pathlib.Path("/mnt/data/DV/work/v1_2/p1_design_review/probe")
LIB = pathlib.Path("/mnt/data/DV/DVTrim/build/v110-runtime/libdvtrim.so")
PROBE = ROOT / "build" / "offline_meta_probe"
OUT = ROOT / "out"


class DvtWarning(ctypes.Structure):
    _fields_ = [("video_frames", ctypes.c_uint64), ("rpu_frames", ctypes.c_uint64),
                ("padded_frames", ctypes.c_uint64), ("message", ctypes.c_char_p)]


WARN_FN = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(DvtWarning))


def load():
    lib = ctypes.CDLL(str(LIB))
    lib.dvt_version.restype = ctypes.c_char_p
    lib.dvt_create.argtypes = [ctypes.c_char_p, ctypes.c_uint64, WARN_FN, ctypes.c_void_p,
                               ctypes.POINTER(ctypes.c_void_p), ctypes.c_char_p,
                               ctypes.c_size_t]
    lib.dvt_create.restype = ctypes.c_int
    lib.dvt_destroy.argtypes = [ctypes.c_void_p]
    lib.dvt_destroy.restype = None
    return lib


def v110_create(lib, path, video):
    clip = ctypes.c_void_p()
    err = ctypes.create_string_buffer(1024)
    warnings = []

    def cb(user, w):
        w = w.contents
        warnings.append({"video_frames": w.video_frames, "rpu_frames": w.rpu_frames,
                         "padded_frames": w.padded_frames,
                         "message": w.message.decode() if w.message else ""})

    rc = lib.dvt_create(str(path).encode(), video, WARN_FN(cb), None,
                        ctypes.byref(clip), err, 1024)
    msg = err.value.decode()
    if rc == 0 and clip.value:
        lib.dvt_destroy(clip)
    return {"rc": rc, "error": msg, "warnings": warnings}


def probe_create(path, video):
    r = subprocess.run([str(PROBE), str(path), str(video), "--create-ex", "aggregate"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr)
    d = json.loads(r.stdout)
    ce = d["create_ex"]
    short = [e for e in ce["events"] if e["code"] == 1]
    return {"status": ce["status"], "error": ce["error"],
            "short": short, "selected": [
                {"source": f["trim_source"], "tid": f["selected_tid"],
                 "slope": f["trim"]["slope"], "offset": f["trim"]["offset"]}
                for f in d["per_frame_verbose"]["frames"]] if d["per_frame_verbose"]["ok"] else []}


def strip_prefix(msg, prefix):
    return msg[len(prefix):] if msg.startswith(prefix) else msg


def main():
    lib = load()
    version = lib.dvt_version().decode()
    if version != "1.1.0":
        raise SystemExit(f"unexpected 1.1.0 library version: {version}")

    inputs = ROOT / "out" / "inputs"
    parity_cases = [
        ("no_dm_first", inputs / "no_dm_first.rpu", 1, "error"),
        ("compressed_first", inputs / "compressed_first.rpu", 1, "error"),
        ("corrupt_tail", inputs / "corrupt_tail.rpu", 2, "error"),
        ("empty_nal_first", inputs / "empty_nal_first.rpu", 2, "error"),
        ("no_v40", inputs / "no_v40.rpu", 1, "ok"),
        ("rv_l2_allfields", P1REV / "rpu" / "rv_l2_allfields.rpu", 1, "ok"),
        ("rv_l2_order_t49_t28_t1", P1REV / "rpu" / "rv_l2_order_t49_t28_t1.rpu", 1, "ok"),
        ("rv_l2_dup_t1", P1REV / "rpu" / "rv_l2_dup_t1.rpu", 1, "ok"),
        ("twoliftfourwithoutlfive", P1REV / "rpu" / "rv_l2_lift04_nol5.rpu", 1, "ok"),
        ("rv_l2_ms_minus1", P1REV / "rpu" / "rv_l2_ms_minus1.rpu", 1, "ok"),
    ]
    policy_cases = [
        ("rv_l8_only", P1REV / "rpu" / "rv_l8_only.rpu", 1, "L8-only: 1.1.0 rejects (no 2081); 1.2.0 uses L8 fallback"),
        ("rv_l2_only_t28", P1REV / "rpu" / "rv_l2_only_t28.rpu", 1, "T28 only: 1.1.0 rejects (no 2081); 1.2.0 uses T28 fallback"),
        ("rv_l2_t42_only", P1REV / "rpu" / "rv_l2_t42_only.rpu", 1, "T42 only: 1.1.0 rejects (no 2081); 1.2.0 neutral + L2_UNKNOWN_TARGET"),
        ("rv_dup_l2_2081", P1REV / "crafted" / "rv_dup_l2_2081.rpu", 1, "duplicate 2081: 1.1.0 errors; 1.2.0 last wins + L2_DUPLICATE"),
        ("no_dm_tail", ROOT / "out" / "inputs" / "no_dm_tail.rpu", 3, "no-DM tail inherits L8: 1.1.0 errors (no 2081); 1.2.0 uses L8 fallback"),
    ]

    parity = []
    for name, path, video, expect in parity_cases:
        a = v110_create(lib, path, video)
        b = probe_create(path, video)
        if expect == "error":
            ok = (a["rc"] != 0 and b["status"] != 0 and
                  strip_prefix(a["error"], "dvt_create: ") ==
                  strip_prefix(b["error"], "dvt_create_ex: "))
        else:
            ok = (a["rc"] == 0 and b["status"] == 0)
        parity.append({"name": name, "video_frames": video, "expect": expect,
                       "v110": a, "p1_b2b": b, "pass": ok})

    # Short-RPU warning payload parity (2 RPU frames, 4 video frames; the RPU
    # has T1 in frame 1, so 1.1.0 accepts it).
    short_path = P1REV / "rpu" / "rv_shot2_l2_t28_frame1_t1.rpu"
    a = v110_create(lib, short_path, 4)
    b = probe_create(short_path, 4)
    old = a["warnings"][0] if a["warnings"] else None
    new = b["short"][0] if b["short"] else None
    short_ok = bool(old and new and old["video_frames"] == new["value0"] and
                    old["rpu_frames"] == new["value1"] and
                    old["padded_frames"] == new["value2"] and
                    old["message"] == new["message"])
    short_parity = {"rpu": short_path.name, "video_frames": 4,
                    "v110": a, "p1_b2b_short": new, "pass": short_ok}

    policy = []
    for name, path, video, note in policy_cases:
        a = v110_create(lib, path, video)
        b = probe_create(path, video)
        policy.append({"name": name, "video_frames": video, "note": note,
                       "v110": {"rc": a["rc"], "error": a["error"]},
                       "p1_b2b": {"status": b["status"], "error": b["error"],
                                  "selected": b["selected"]},
                       "differs_as_intended": (a["rc"] != 0) != (b["status"] != 0) or
                                              (a["rc"] != 0 and b["status"] != 0 and
                                               strip_prefix(a["error"], "dvt_create: ") !=
                                               strip_prefix(b["error"], "dvt_create_ex: "))})

    results = {"v110_version": version,
               "library": str(LIB),
               "parity_cases": parity,
               "short_rpu_parity": short_parity,
               "policy_differences": policy,
               "pass": all(p["pass"] for p in parity) and short_ok}
    (OUT / "v110_error_parity.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({"pass": results["pass"],
                      "parity": [(p["name"], p["pass"]) for p in parity],
                      "short_parity": short_ok,
                      "policy_differs": [(p["name"], p["differs_as_intended"]) for p in policy]},
                     ensure_ascii=False, indent=1))
    return 0 if results["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
