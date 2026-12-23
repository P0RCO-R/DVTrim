#!/usr/bin/env python3
"""DVTrim 1.2.0 P1-B3b end-to-end RGB16 acceptance (AVX2 default and scalar).

Renders RGB16 -> RGB16 through the production offline clip API
(render_rgb16_frame, exposed by the dvtrim_render_rgb16 tool) and compares
against cm_offline references generated from RPU-reconstructed XML (P0-6).
Both kernels are checked: --kernel default (AVX2 row kernels) and --kernel
scalar (scalar reference kernels).  Acceptance is 0 LSB for both.

Acceptance scope (P0-6): ACCEPT-CORE / ACCEPT-RPUORDER / ACCEPT-AUX / DOC-ONLY
cases (known L2/L8 TIDs only) plus the 12 P0-2 cases.  Unknown-target cases are
intentional deviations of decision C and are excluded.

Also runs a ctypes check of the production C ABI: YUV output structure (<<6,
padded strides, frame-index errors), the DEE engine, and default (AVX2) vs
scalar kernel equality through dvt_render.

This script is the P1-B3b copy of work/v1_2/p1_b3a/scripts/e2e_rgb16.py; it
uses the P1-B3b build directory and the --kernel option of the render tool.
"""
from __future__ import annotations

import ctypes as ct
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import numpy as np

ROOT = Path("/mnt/data/DV")
BUILD = ROOT / "work/v1_2/p1_b3b/lead_build"
CLI = BUILD / "dvtrim_render_rgb16"
P06 = ROOT / "work/v1_2/p0_6_refxml"
WORK = ROOT / "work/v1_2/p1_b3b/e2e"
OUT_JSON = ROOT / "work/v1_2/p1_b3b/results_e2e_rgb16_lead.json"

sys.path.insert(0, str(ROOT / "work/v1_2/p1_core/tests"))
from common import read_tiff  # noqa: E402

SMALL = ROOT / "work/v1_2/p0_1b_review/input/small.tif"
SEQ0 = ROOT / "work/v1_2/p0_1b_review/input/seq/frame_000.tif"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rpu_for(name: str) -> Path:
    if name.startswith("rv_"):
        for sub in ("rpu", "crafted"):
            p = ROOT / "work/v1_2/p1_design_review/probe" / sub / (name + ".rpu")
            if p.is_file():
                return p
        raise FileNotFoundError(name)
    if name.startswith("p02_"):
        case = name[len("p02_"):].rsplit("_v", 1)[0]
        return ROOT / "work/v1_2/p0_2_mapping/rpu" / (case + ".rpu")
    raise KeyError(name)


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    runs = json.load(open(P06 / "results/cm_offline_recon_runs.json"))
    manifest = json.load(open(P06 / "results/recon_manifest.json"))
    cls_of = {c["name"]: c["cls"] for c in manifest["generated"]}

    # Cache raw inputs by source tif.
    raw_cache: dict[str, Path] = {}

    def raw_of(tif: Path) -> Path:
        key = str(tif)
        if key not in raw_cache:
            img = read_tiff(tif)
            p = WORK / (tif.stem + "_in.raw")
            img.astype("<u2").tofile(p)
            raw_cache[key] = p
        return raw_cache[key]

    accept_classes = {"id_accept", "flatten_accept", "rpu_order_accept", "extras",
                      "dedup_note"}
    cases = []
    skipped = []
    for name, run in sorted(runs.items()):
        if name.startswith("rv_"):
            cls = cls_of.get(name, "unknown")
            if cls not in accept_classes:
                skipped.append({"name": name, "cls": cls, "reason": "intentional deviation"})
                continue
        cases.append((name, run))

    results = []
    total_bad = 0
    total_maxdiff = 0
    total_pixels = 0
    per_kernel = {}
    for kernel in ("default", "scalar"):
        k_bad = 0
        k_max = 0
        k_pixels = 0
        for name, run in cases:
            rpu = rpu_for(name)
            nframes = int(run["nframes"])
            outputs = run["outputs"]
            if nframes == 1:
                input_tif = SMALL
            else:
                input_tif = SEQ0  # P0-6 sequence frames are identical
            raw_in = raw_of(input_tif)
            img = read_tiff(input_tif)
            h, w = img.shape[0], img.shape[1]
            case_bad = 0
            case_max = 0
            frames = []
            for fi in range(nframes):
                raw_out = WORK / f"{name}_f{fi}_{kernel}_out.raw"
                cmd = [str(CLI), "--rpu", str(rpu), "--video-frames", str(nframes),
                       "--frame", str(fi), "--width", str(w), "--height", str(h),
                       "--in", str(raw_in), "--out", str(raw_out),
                       "--kernel", kernel]
                proc = subprocess.run(cmd, capture_output=True, text=True)
                if proc.returncode != 0:
                    case_bad = -1
                    case_max = -1
                    frames.append({"frame": fi, "error": proc.stderr.strip()})
                    continue
                out = np.fromfile(raw_out, dtype="<u2").reshape(h, w, 3)
                ref = read_tiff(P06 / outputs[fi]["path"])
                d = np.abs(out.astype(np.int32) - ref.astype(np.int32))
                bad = int(np.sum(d.reshape(-1, 3).max(1) > 0))
                mx = int(d.max())
                case_bad += bad
                case_max = max(case_max, mx)
                frames.append({"frame": fi, "bad": bad, "maxdiff": mx,
                               "ref": outputs[fi]["path"]})
            k_bad += max(case_bad, 0)
            k_max = max(k_max, case_max)
            k_pixels += w * h * nframes
            results.append({
                "name": name,
                "kernel": kernel,
                "cls": cls_of.get(name, "p02"),
                "rpu": str(rpu.relative_to(ROOT)),
                "rpu_sha256": sha256(rpu),
                "input": str(input_tif.relative_to(ROOT)),
                "frames": nframes,
                "bad": case_bad,
                "maxdiff": case_max,
                "detail": frames,
            })
            print(f"{kernel:7s} {name}: frames={nframes} bad={case_bad} maxdiff={case_max}",
                  flush=True)
        per_kernel[kernel] = {"cases": len(cases), "pixels": k_pixels, "bad": k_bad,
                              "maxdiff": k_max}
        total_bad += k_bad
        total_maxdiff = max(total_maxdiff, k_max)
        total_pixels += k_pixels

    passed = all(r["bad"] == 0 and r["maxdiff"] == 0 for r in results)
    print(f"\nRGB16 acceptance: {len(cases)} cases x 2 kernels, {total_pixels} pixels, "
          f"bad={total_bad}, maxdiff={total_maxdiff}, skipped={len(skipped)}")

    # ---- YUV structure check through the production C ABI -------------------
    yuv_check = {}
    try:
        lib = ct.CDLL(str(ROOT / "work/v1_2/p1_b3b/lead_runtime/libdvtrim.so"))

        class Frame(ct.Structure):
            _fields_ = [("y", ct.POINTER(ct.c_uint16)), ("u", ct.POINTER(ct.c_uint16)),
                        ("v", ct.POINTER(ct.c_uint16)), ("y_stride", ct.c_size_t),
                        ("u_stride", ct.c_size_t), ("v_stride", ct.c_size_t)]

        class Opts(ct.Structure):
            _fields_ = [("struct_size", ct.c_uint32), ("engine", ct.c_uint32),
                        ("warning_mode", ct.c_uint32), ("reserved", ct.c_uint32 * 5)]

        class ROpts(ct.Structure):
            _fields_ = [("kernel", ct.c_uint32), ("reserved", ct.c_uint32 * 3)]

        lib.dvt_version.restype = ct.c_char_p
        lib.dvt_create_ex.argtypes = [ct.c_char_p, ct.c_uint64, ct.POINTER(Opts),
                                      ct.c_void_p, ct.c_void_p, ct.POINTER(ct.c_void_p),
                                      ct.c_char_p, ct.c_size_t]
        lib.dvt_create_ex.restype = ct.c_int
        lib.dvt_render.argtypes = [ct.c_void_p, ct.c_uint64, ct.c_uint32, ct.c_uint32,
                                   ct.POINTER(Frame), ct.POINTER(Frame), ct.c_void_p,
                                   ct.c_char_p, ct.c_size_t]
        lib.dvt_render.restype = ct.c_int
        lib.dvt_destroy.argtypes = [ct.c_void_p]
        lib.dvt_destroy.restype = None

        w, h = 16, 8
        cw, ch = w // 2, h // 2
        y = np.full((h, w), 500, dtype=np.uint16)
        u = np.full((ch, cw), 2048, dtype=np.uint16)
        v = np.full((ch, cw), 2048, dtype=np.uint16)
        # padded rows
        yp = np.full((h, w + 4), 0xAAAA, dtype=np.uint16)
        up = np.full((ch, cw + 4), 0xAAAA, dtype=np.uint16)
        vp = np.full((ch, cw + 4), 0xAAAA, dtype=np.uint16)
        yp[:, :w] = y
        up[:, :cw] = u
        vp[:, :cw] = v
        fin = Frame(yp.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                    up.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                    vp.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                    yp.strides[0], up.strides[0], vp.strides[0])
        fout = Frame(yp.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                     up.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                     vp.ctypes.data_as(ct.POINTER(ct.c_uint16)),
                     yp.strides[0], up.strides[0], vp.strides[0])
        neutral_rpu = ROOT / "work/v1_2/p0_2_mapping/rpu/neutral.rpu"
        ro_scalar = ROpts()
        ro_scalar.kernel = 0
        for engine in (0, 1):
            opts = Opts()
            opts.struct_size = ct.sizeof(Opts)
            opts.engine = engine
            opts.warning_mode = 0
            out = ct.c_void_p()
            err = ct.create_string_buffer(1024)
            rc = lib.dvt_create_ex(str(neutral_rpu).encode(), 1, ct.byref(opts), None, None,
                                   ct.byref(out), err, 1024)
            entry = {"create_rc": rc, "error": err.value.decode()}
            planes = {}
            if rc == 0:
                for kernel in ("default", "scalar"):
                    yp[:, :w] = y
                    up[:, :cw] = u
                    vp[:, :cw] = v
                    ro = None if kernel == "default" else ct.byref(ro_scalar)
                    rc2 = lib.dvt_render(out, 0, w, h, ct.byref(fin), ct.byref(fout), ro,
                                         err, 1024)
                    entry[f"render_rc_{kernel}"] = rc2
                    entry[f"low6_zero_{kernel}"] = bool(
                        (np.all(yp[:, :w] & 0x3F == 0)) and (np.all(up[:, :cw] & 0x3F == 0))
                        and (np.all(vp[:, :cw] & 0x3F == 0)))
                    entry[f"padding_untouched_{kernel}"] = bool(
                        np.all(yp[:, w:] == 0xAAAA) and np.all(up[:, cw:] == 0xAAAA)
                        and np.all(vp[:, cw:] == 0xAAAA))
                    planes[kernel] = (yp[:, :w].copy(), up[:, :cw].copy(),
                                      vp[:, :cw].copy())
                entry["default_eq_scalar"] = bool(
                    all(np.array_equal(planes["default"][i], planes["scalar"][i])
                        for i in range(3)))
                err2 = ct.create_string_buffer(1024)
                rc3 = lib.dvt_render(out, 7, w, h, ct.byref(fin), ct.byref(fout), None,
                                     err2, 1024)
                entry["oob_rc"] = rc3
                entry["oob_error"] = err2.value.decode()
                lib.dvt_destroy(out)
            yuv_check["dee" if engine == 1 else "cm_offline"] = entry
        yuv_check["version"] = lib.dvt_version().decode()
        yuv_check["ok"] = all(
            yuv_check[k].get("create_rc") == 0
            and yuv_check[k].get("render_rc_default") == 0
            and yuv_check[k].get("render_rc_scalar") == 0
            and yuv_check[k].get("low6_zero_default") and yuv_check[k].get("low6_zero_scalar")
            and yuv_check[k].get("padding_untouched_default")
            and yuv_check[k].get("padding_untouched_scalar")
            and yuv_check[k].get("default_eq_scalar")
            and yuv_check[k].get("oob_rc") == 3
            for k in ("cm_offline", "dee")) and yuv_check["version"] == "1.2.0"
    except Exception as exc:  # pragma: no cover
        yuv_check = {"ok": False, "error": str(exc)}
    print("YUV structure check:", json.dumps(yuv_check, indent=0))

    json.dump({
        "generated": "work/v1_2/p1_b3b/scripts/e2e_rgb16.py",
        "cli": str(CLI),
        "reference": "work/v1_2/p0_6_refxml (cm_offline from RPU-reconstructed XML)",
        "accept_classes": sorted(accept_classes),
        "kernels": ["default", "scalar"],
        "cases": results,
        "skipped": skipped,
        "totals": {"cases": len(results), "pixels": total_pixels, "bad": total_bad,
                   "maxdiff": total_maxdiff, "skipped": len(skipped),
                   "per_kernel": per_kernel},
        "passed": passed,
        "yuv_structure": yuv_check,
    }, open(OUT_JSON, "w"), indent=1)
    return 0 if passed and yuv_check.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
