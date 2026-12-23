#!/usr/bin/env python3
"""Independent P1-B3 review RGB16 acceptance (fresh implementation).

Reads the P0-6 reference outputs (cm_offline run on RPU-reconstructed XML) and
compares them with the production offline RGB16 renderer built in this review
(work/v1_2/p1_b3_review/build_full/dvtrim_render_rgb16, default=AVX2 and
scalar kernels).

Case list is derived independently from:
  * experiments/v1_2/p0_6/results/acceptance_matrix.tsv  (class of each rv_*)
  * experiments/v1_2/p0_6/results/cm_offline_recon_runs.json (runs/outputs)
  * work/v1_2/p0_2_mapping/rpu/*.rpu (12 P0-2 cases)
  * work/v1_2/p1_design_review/probe/{json,rpu,crafted} (RPU + dovi_tool JSON)

For the 26 unknown_target cases, decision C is evaluated from the RPU JSON:
effective trim is chosen by the decision-C rules, then the expected reference
is the P0-6 output of the accepted case that has the same base metadata
(L1/L5/source) and the same effective trim tuple.  This verifies that unknown
cases behave as decision C says without trusting any existing report.

Outputs results_p1_b3_review_rgb16.json (also merged by the caller).
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np


ROOT = Path("/mnt/data/DV")
REVIEW = ROOT / "work/v1_2/p1_b3_review"
REPO = ROOT / "DVTrim"
CLI = REVIEW / "build_full/dvtrim_render_rgb16"
P06 = ROOT / "work/v1_2/p0_6_refxml"
P06_RESULTS = REPO / "experiments/v1_2/p0_6/results"
PROBE = ROOT / "work/v1_2/p1_design_review/probe"
P02 = ROOT / "work/v1_2/p0_2_mapping"
OUT = REVIEW / "out/rgb16"
OUT.mkdir(parents=True, exist_ok=True)

L2_WHITELIST = {2081: 1, 2851: 28, 3079: 49}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_tiff_rgb16(path: Path) -> np.ndarray:
    """Minimal independent TIFF reader for uncompressed 16-bit RGB, chunky.

    Parses the IFD directly instead of using a library so the pixel decoding is
    fully under this audit's control (PIL silently converts 16-bit RGB TIFFs to
    8-bit)."""
    d = path.read_bytes()
    if d[:2] != b"II" or struct.unpack("<H", d[2:4])[0] != 42:
        raise RuntimeError(f"{path}: not a little-endian classic TIFF")
    off = struct.unpack("<I", d[4:8])[0]
    n = struct.unpack("<H", d[off:off + 2])[0]
    tags = {}
    for i in range(n):
        e = off + 2 + 12 * i
        tag, typ, cnt, val = struct.unpack("<HHII", d[e:e + 12])
        raw = d[e + 8:e + 12]
        if typ == 3:  # SHORT
            if cnt == 1:
                vals = [struct.unpack("<H", raw[:2])[0]]
            else:
                vals = list(struct.unpack("<%dH" % cnt, d[val:val + 2 * cnt]))
        elif typ == 4:  # LONG
            if cnt == 1:
                vals = [val]
            else:
                vals = list(struct.unpack("<%dI" % cnt, d[val:val + 4 * cnt]))
        else:
            vals = [val]
        tags[tag] = vals
    w, h = tags[256][0], tags[257][0]
    bps = tags.get(258)
    if bps is None or any(b != 16 for b in bps):
        raise RuntimeError(f"{path}: not 16-bit (bits={bps})")
    if tags.get(259, [1])[0] != 1:
        raise RuntimeError(f"{path}: compressed TIFF unsupported")
    if tags.get(262, [2])[0] != 2:
        raise RuntimeError(f"{path}: not RGB photometric")
    if tags.get(277, [1])[0] != 3:
        raise RuntimeError(f"{path}: samples/pixel != 3")
    if tags.get(284, [1])[0] != 1:
        raise RuntimeError(f"{path}: planar config != chunky")
    if len(tags[273]) != 1 or len(tags.get(279, [])) != 1:
        raise RuntimeError(f"{path}: expected a single strip")
    if tags.get(278, [h])[0] != h:
        raise RuntimeError(f"{path}: rows-per-strip != height")
    strip_off, strip_len = tags[273][0], tags[279][0]
    if strip_len != w * h * 3 * 2:
        raise RuntimeError(f"{path}: strip length {strip_len} != {w*h*6}")
    a = np.frombuffer(d, dtype="<u2", count=w * h * 3, offset=strip_off)
    return a.reshape(h, w, 3)


def load_json(name: str):
    candidates = [name]
    if name.startswith("p02_"):
        candidates.insert(0, name[len("p02_"):].rsplit("_v", 1)[0])
    for cand in candidates:
        for d in (PROBE / "json", P02 / "json"):
            p = d / (cand + ".json")
            if p.is_file():
                x = json.load(open(p))
                return x if isinstance(x, list) else [x]
    raise FileNotFoundError(name)


def blocks_of(frame: dict):
    dm = frame["vdr_dm_data"]
    out = []
    for m in ("cmv29_metadata", "cmv40_metadata"):
        md = dm.get(m)
        if md:
            out.extend(md["ext_metadata_blocks"])
    return dm, out


def base_key(frame: dict):
    dm, bs = blocks_of(frame)
    l1 = next((b["Level1"] for b in bs if "Level1" in b), None)
    l5 = next((b["Level5"] for b in bs if "Level5" in b), None)
    l1k = (l1["min_pq"], l1["avg_pq"], l1["max_pq"]) if l1 else None
    l5k = ((l5["active_area_top_offset"], l5["active_area_bottom_offset"],
            l5["active_area_left_offset"], l5["active_area_right_offset"])
           if l5 else None)
    return (l1k, l5k, dm["source_min_pq"], dm["source_max_pq"], dm["source_diagonal"])


def effective_trim(frame: dict):
    """Decision-C trim selection.  Returns (source, tid, trim tuple) where trim
    tuple = (slope, offset, power, chroma, sat, ms)."""
    _, bs = blocks_of(frame)
    l2 = [b["Level2"] for b in bs if "Level2" in b]
    l8 = [b["Level8"] for b in bs if "Level8" in b]
    if l2:
        for target in (2081, 2851, 3079):
            hits = [b for b in l2 if b["target_max_pq"] == target]
            if hits:
                b = hits[-1]
                return ("l2", L2_WHITELIST[target],
                        (b["trim_slope"], b["trim_offset"], b["trim_power"],
                         b["trim_chroma_weight"], b["trim_saturation_gain"], b["ms_weight"]))
        return ("neutral", 0, (2048, 2048, 2048, 2048, 2048, 2048))
    if l8:
        first = l8[0].get("target_display_index")
        hits = [b for b in l8 if b.get("target_display_index") == first]
        b = hits[-1]
        return ("l8", first,
                (b.get("trim_slope", 2048), b.get("trim_offset", 2048),
                 b.get("trim_power", 2048), b.get("trim_chroma_weight", 2048),
                 b.get("trim_saturation_gain", 2048), b.get("ms_weight", 2048)))
    return ("neutral", 0, (2048, 2048, 2048, 2048, 2048, 2048))


def rpu_path(name: str) -> Path:
    if name.startswith("rv_"):
        for sub in ("rpu", "crafted"):
            p = PROBE / sub / (name + ".rpu")
            if p.is_file():
                return p
        raise FileNotFoundError(name)
    if name.startswith("p02_"):
        case = name[len("p02_"):].rsplit("_v", 1)[0]
        return P02 / "rpu" / (case + ".rpu")
    raise KeyError(name)


def main() -> int:
    runs = json.load(open(P06_RESULTS / "cm_offline_recon_runs.json"))
    matrix = {}
    for line in open(P06_RESULTS / "acceptance_matrix.tsv"):
        parts = line.rstrip("\n").split("\t")
        if parts[0] == "name":
            continue
        matrix[parts[0]] = {"cls": parts[1], "scope": parts[2], "unknown": parts[7],
                            "sha12": parts[9], "py0": parts[10]}
    accept_cls = {"id_accept", "flatten_accept", "rpu_order_accept", "extras", "dedup_note"}

    # ---- sanity: P0-6 reference files match the recorded hashes ------------
    ref_meta = {}
    for name, run in runs.items():
        for i, o in enumerate(run["outputs"]):
            p = P06 / o["path"]
            h = sha256_file(p)
            if h != o["sha256"]:
                raise SystemExit(f"reference hash mismatch: {name} frame {i}")
            ref_meta[(name, i)] = {"path": str(p), "sha256": h}

    # ---- classify cases ----------------------------------------------------
    accept = []   # (name, nframes)
    unknown = []
    for name in sorted(runs):
        if name.startswith("p02_"):
            accept.append(name)
        else:
            cls = matrix[name]["cls"]
            (accept if cls in accept_cls else unknown).append(name)
    assert len(accept) == 43, len(accept)
    assert len(unknown) == 26, len(unknown)

    # ---- reference index by (base, effective trim) from ACCEPTED cases -----
    # Used only to validate the decision-C behaviour of the unknown cases.
    ref_index: dict[tuple, dict] = {}
    ref_by_trim: dict[tuple, list] = {}
    for name in accept:
        rpu = rpu_path(name)
        frames_json = load_json(name)
        nf = len(runs[name]["outputs"])
        for fi in range(nf):
            fr = frames_json[fi] if fi < len(frames_json) else frames_json[-1]
            key = (base_key(fr), effective_trim(fr)[2])
            meta = ref_meta[(name, fi)]
            if key in ref_index and ref_index[key]["sha256"] != meta["sha256"]:
                raise SystemExit(f"reference index conflict for {name} frame {fi}: {key}")
            ref_index[key] = {"case": name, "frame": fi, **meta}
            ref_by_trim.setdefault(effective_trim(fr)[2], set()).add(meta["sha256"])

    # ---- run DVTrim ---------------------------------------------------------
    results = {"accept": [], "unknown": [], "kernels": {}, "totals": {}}
    raw_cache: dict[str, Path] = {}

    def raw_of(tif: Path) -> Path:
        key = str(tif)
        if key not in raw_cache:
            img = read_tiff_rgb16(tif)
            p = OUT / (tif.stem + "_in.raw")
            img.astype("<u2").tofile(p)
            raw_cache[key] = p
        return raw_cache[key]

    def run_cli(rpu: Path, nframes: int, frame: int, w: int, h: int, raw_in: Path,
                kernel: str) -> np.ndarray:
        raw_out = OUT / f"{rpu.stem}_f{frame}_{kernel}.raw"
        cmd = [str(CLI), "--rpu", str(rpu), "--video-frames", str(nframes),
               "--frame", str(frame), "--width", str(w), "--height", str(h),
               "--in", str(raw_in), "--out", str(raw_out), "--kernel", kernel]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"CLI failed ({p.returncode}): {p.stderr.strip()}")
        return np.fromfile(raw_out, dtype="<u2").reshape(h, w, 3)

    # accept cases: DVTrim vs P0-6 reference
    for kernel in ("default", "scalar"):
        kpix = kbad = 0
        kmax = 0
        for name in accept:
            rpu = rpu_path(name)
            nf = len(runs[name]["outputs"])
            # input tif per frame from the recorded cm_offline command
            cmd = runs[name]["cmd"]
            in_arg = next(a for a in cmd if a.endswith(".tif") and "frame_" in a or a.endswith("small.tif"))
            frames_in = []
            for fi in range(nf):
                if "###" in in_arg:
                    frames_in.append(Path(in_arg.replace("###", f"{fi:03d}")))
                else:
                    frames_in.append(Path(in_arg))
            case_bad = 0
            case_max = 0
            frames = []
            for fi in range(nf):
                img_in = read_tiff_rgb16(frames_in[fi])
                h, w = img_in.shape[0], img_in.shape[1]
                ref = read_tiff_rgb16(P06 / runs[name]["outputs"][fi]["path"])
                if ref.shape != img_in.shape:
                    raise SystemExit(f"shape mismatch {name}: {ref.shape} vs {img_in.shape}")
                out = run_cli(rpu, nf, fi, w, h, raw_of(frames_in[fi]), kernel)
                d = np.abs(out.astype(np.int32) - ref.astype(np.int32))
                bad = int((d.reshape(-1, 3).max(1) > 0).sum())
                mx = int(d.max())
                case_bad += bad
                case_max = max(case_max, mx)
                kpix += w * h
                frames.append({"frame": fi, "bad": bad, "maxdiff": mx,
                               "out_sha256": hashlib.sha256(out.tobytes()).hexdigest(),
                               "ref_sha256": ref_meta[(name, fi)]["sha256"]})
            kbad += case_bad
            kmax = max(kmax, case_max)
            results["accept"].append({"name": name, "kernel": kernel,
                                      "cls": matrix.get(name, {}).get("cls", "p02"),
                                      "rpu": str(rpu.relative_to(ROOT)),
                                      "nframes": nf, "bad": case_bad,
                                      "maxdiff": case_max, "frames": frames})
            print(f"[accept:{kernel}] {name}: frames={nf} bad={case_bad} maxdiff={case_max}",
                  flush=True)
        results["kernels"][kernel] = {"accept_cases": len(accept), "pixels": kpix,
                                      "bad": kbad, "maxdiff": kmax}

    # unknown cases: decision-C expected trim -> expected reference output
    for kernel in ("default", "scalar"):
        kpix = kbad = kmax = 0
        for name in unknown:
            rpu = rpu_path(name)
            frames_json = load_json(name)
            nf = len(runs[name]["outputs"])
            cmd = runs[name]["cmd"]
            in_arg = next(a for a in cmd if a.endswith(".tif") and ("frame_" in a or a.endswith("small.tif")))
            frames = []
            for fi in range(nf):
                fr = frames_json[fi] if fi < len(frames_json) else frames_json[-1]
                src, tid, trim = effective_trim(fr)
                key = (base_key(fr), trim)
                exp = ref_index.get(key)
                if exp is None:
                    raise SystemExit(f"no accepted reference for {name} frame {fi}: {key}")
                frames_in = Path(in_arg.replace("###", f"{fi:03d}")) if "###" in in_arg else Path(in_arg)
                img_in = read_tiff_rgb16(frames_in)
                h, w = img_in.shape[0], img_in.shape[1]
                out = run_cli(rpu, nf, fi, w, h, raw_of(frames_in), kernel)
                ref = read_tiff_rgb16(P06 / exp["path"])
                d = np.abs(out.astype(np.int32) - ref.astype(np.int32))
                bad = int((d.reshape(-1, 3).max(1) > 0).sum())
                mx = int(d.max())
                kpix += w * h
                kbad += bad
                kmax = max(kmax, mx)
                # cm_offline's own output for the unknown case (documented deviation)
                cm_ref = read_tiff_rgb16(P06 / runs[name]["outputs"][fi]["path"])
                dcm = np.abs(out.astype(np.int32) - cm_ref.astype(np.int32))
                frames.append({
                    "frame": fi, "decision_c_source": src, "selected_tid": tid,
                    "expected_ref_case": exp["case"], "expected_ref_frame": exp["frame"],
                    "expected_ref_sha256": exp["sha256"], "bad_vs_expected": bad,
                    "maxdiff_vs_expected": mx,
                    "out_sha256": hashlib.sha256(out.tobytes()).hexdigest(),
                    "cm_offline_output": runs[name]["outputs"][fi]["path"],
                    "cm_offline_sha256": ref_meta[(name, fi)]["sha256"],
                    "bad_vs_cm_offline": int((dcm.reshape(-1, 3).max(1) > 0).sum()),
                    "maxdiff_vs_cm_offline": int(dcm.max()),
                    "equals_cm_offline": bool(np.array_equal(out, cm_ref)),
                })
            results["unknown"].append({"name": name, "kernel": kernel, "cls": "unknown_target",
                                       "nframes": nf, "bad": kbad, "maxdiff": kmax,
                                       "frames": frames})
            print(f"[unknown:{kernel}] {name}: bad_vs_expected={kbad} maxdiff={kmax} "
                  f"cm_offline_equal={[f['equals_cm_offline'] for f in frames]}", flush=True)
        results["kernels"][kernel]["unknown_cases"] = len(unknown)
        results["kernels"][kernel]["unknown_pixels"] = kpix
        results["kernels"][kernel]["unknown_bad"] = kbad
        results["kernels"][kernel]["unknown_maxdiff"] = kmax

    # scalar vs default bit equality for every rendered case
    scalar_mismatch = 0
    by_key = {}
    for r in results["accept"]:
        by_key[(r["name"], r["kernel"])] = r
    for name in accept:
        a = by_key[(name, "default")]
        b = by_key[(name, "scalar")]
        for fa, fb in zip(a["frames"], b["frames"]):
            if fa["out_sha256"] != fb["out_sha256"]:
                scalar_mismatch += 1
    results["scalar_vs_default_mismatch"] = scalar_mismatch

    results["totals"] = {
        "accept_cases": len(accept),
        "unknown_cases": len(unknown),
        "pixels_accept_per_kernel": results["kernels"]["default"]["pixels"],
        "pixels_unknown_per_kernel": results["kernels"]["default"]["unknown_pixels"],
        "bad_accept": results["kernels"]["default"]["bad"] + results["kernels"]["scalar"]["bad"],
        "bad_unknown": (results["kernels"]["default"]["unknown_bad"]
                        + results["kernels"]["scalar"]["unknown_bad"]),
        "maxdiff_accept": max(results["kernels"]["default"]["maxdiff"],
                              results["kernels"]["scalar"]["maxdiff"]),
        "maxdiff_unknown": max(results["kernels"]["default"]["unknown_maxdiff"],
                               results["kernels"]["scalar"]["unknown_maxdiff"]),
    }
    print(json.dumps(results["totals"], indent=1))
    with open(REVIEW / "results_p1_b3_review_rgb16.json", "w") as f:
        json.dump(results, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
