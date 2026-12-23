#!/usr/bin/env python3
"""P1-B2b corpus / cmlog / timeline comparison and result assembly.

Reads (read-only):
  * p1_design_review/probe/rpu/*.rpu + crafted/*.rpu (59 RPUs)
  * p1_design_review/probe/block_order_summary.json
  * p1_design_review/probe/cmlogs/*.log + cmout/*.tif
  * p1_design_review/scripts/run_cm_offline.sh (case -> XML/RPU mapping)
  * p1_bridge_v2/out/crafted/*.rpu
  * out/inputs/*.rpu (created by scripts/make_inputs.py)
Writes:
  * out/corpus/<name>.json (probe output per RPU)
  * out/corpus_results.json
  * results_p1_b2b_meta.json (merged with out/unit_results.json)
"""
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
P1REV = pathlib.Path("/mnt/data/DV/work/v1_2/p1_design_review")
P1BR = pathlib.Path("/mnt/data/DV/work/v1_2/p1_bridge_v2")
PROBE = ROOT / "build" / "offline_meta_probe"
OUT = ROOT / "out"
CORPUS_OUT = OUT / "corpus"
CORPUS_OUT.mkdir(parents=True, exist_ok=True)

TARGET_TID = {2081: 1, 2851: 28, 3079: 49}
PRIORITY = [(1, 2081), (28, 2851), (49, 3079)]
NEUTRAL_TRIM = {"slope": 2048, "offset": 2048, "power": 2048,
                "chroma_weight": 2048, "saturation_gain": 2048, "ms_weight": 2048}
# Reference cm_offline outputs from P0-1b (single input frame small.tif).
REF_TRIM_BY_HASH = {
    "0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093": ("neutral", NEUTRAL_TRIM),
    "b89b5b45fdd63531c891d6669455d4e91f1791e7a2e3ec4763572bc950e7d91a": (
        "lift 0.2", {"slope": 1638, "offset": 2458, "power": 2048, "chroma_weight": 2048,
                     "saturation_gain": 2048, "ms_weight": 2048}),
    "23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125": (
        "lift 0.4", {"slope": 1229, "offset": 2867, "power": 2048, "chroma_weight": 2048,
                     "saturation_gain": 2048, "ms_weight": 2048}),
}


def run_probe(path, video, create_mode=None):
    cmd = [str(PROBE), str(path), str(video)]
    if create_mode:
        cmd += ["--create-ex", create_mode]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"probe failed for {path}: {r.stderr}")
    return json.loads(r.stdout)


def sha256_file(path):
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Independent selection implementation over block_order_summary.json
# ---------------------------------------------------------------------------
def extras_flags(block):
    flags = 0
    if block.get("target_mid_contrast", 2048) != 2048:
        flags |= 1
    if block.get("clip_trim", 2048) != 2048:
        flags |= 2
    if any(block.get(k, 128) != 128
           for k in ("saturation_vector_field0", "saturation_vector_field5")):
        flags |= 4
    if any(block.get(k, 128) != 128
           for k in ("hue_vector_field0", "hue_vector_field5")):
        flags |= 8
    return flags


def trim_of(block):
    return {"slope": block["trim_slope"], "offset": block["trim_offset"],
            "power": block["trim_power"], "chroma_weight": block["trim_chroma_weight"],
            "saturation_gain": block["trim_saturation_gain"],
            "ms_weight": block["ms_weight"]}


def select_from_summary(frame):
    l2 = [b for b in frame["v29"] if isinstance(b, dict) and b.get("level") == 2]
    l8 = [b for b in frame["v40"] if isinstance(b, dict) and b.get("level") == 8]
    events = []
    out = {"trim_source": "Neutral", "selected_tid": 0,
           "selected_block_index": 0xFFFFFFFF, "selected_block_count": 0,
           "l2_block_count": len(l2), "l8_block_count": len(l8),
           "trim": dict(NEUTRAL_TRIM), "events": events}

    def add(code, tid=0, block_count=0, value0=0, flags=0):
        events.append({"code": code, "tid": tid, "flags": flags,
                       "block_count": block_count, "value0": value0})

    if l2:
        unknown = [b for b in l2 if b["target_max_pq"] not in TARGET_TID]
        chosen = None
        for tid, target in PRIORITY:
            idxs = [i for i, b in enumerate(l2) if b["target_max_pq"] == target]
            if idxs:
                chosen = (tid, idxs[-1], len(idxs))
                break
        if chosen:
            tid, idx, cnt = chosen
            out.update(trim_source="L2", selected_tid=tid, selected_block_index=idx,
                       selected_block_count=cnt, trim=trim_of(l2[idx]))
            if cnt > 1:
                add(4, tid, cnt)
            if tid != 1:
                add(2, tid, cnt)
        if unknown:
            add(10, out["selected_tid"] if chosen else 0, len(unknown),
                unknown[0]["target_max_pq"])
        if l8:
            add(12)
        if chosen:
            for tid, target in PRIORITY:
                cnt = sum(1 for b in l2 if b["target_max_pq"] == target)
                if cnt > 1 and tid != chosen[0]:
                    add(14, tid, cnt)
    elif l8:
        first = l8[0]["target_display_index"]
        if len(l8) > 1:
            add(8, first, len(l8))
        idxs = [i for i, b in enumerate(l8) if b["target_display_index"] == first]
        idx = idxs[-1]
        cnt = len(idxs)
        out.update(trim_source="L8", selected_tid=first, selected_block_index=idx,
                   selected_block_count=cnt, trim=trim_of(l8[idx]))
        add(6, first, 0)
        if first != 1:
            add(3, first, cnt)
        if first not in (1, 28, 49):
            add(11, first, cnt)
        if cnt > 1:
            add(5, first, cnt)
        flags = extras_flags(l8[idx])
        if flags:
            add(9, 0, 0, 0, flags)
        counts = {}
        for b in l8:
            counts[b["target_display_index"]] = counts.get(b["target_display_index"], 0) + 1
        for tid, c in counts.items():
            if tid != first and c > 1:
                add(15, tid, c)
    else:
        add(7)
    events.sort(key=lambda e: (e["code"], e["tid"], e["flags"], e["block_count"], e["value0"]))
    mask = 0
    for e in events:
        mask |= 1 << (e["code"] - 1)
    out["warning_mask"] = mask
    return out


# ---------------------------------------------------------------------------
# Raw block comparison: bridge v2 output vs block_order_summary.json
# ---------------------------------------------------------------------------
def compare_raw_vs_summary(key, raw, sframe):
    issues = []
    n_blocks = 0
    if raw["has_v29"] != sframe.get("has_v29"):
        issues.append(f"has_v29 raw={raw['has_v29']} summary={sframe.get('has_v29')}")
    if raw["has_v40"] != sframe.get("has_v40"):
        issues.append(f"has_v40 raw={raw['has_v40']} summary={sframe.get('has_v40')}")
    if raw["scene_refresh_flag"] != sframe.get("scene_refresh_flag"):
        issues.append(f"scene_refresh raw={raw['scene_refresh_flag']} "
                      f"summary={sframe.get('scene_refresh_flag')}")

    s_l2 = [b for b in sframe["v29"] if isinstance(b, dict) and b.get("level") == 2]
    if len(raw["l2"]) != len(s_l2):
        issues.append(f"l2 count raw={len(raw['l2'])} summary={len(s_l2)}")
    for i, (rb, sb) in enumerate(zip(raw["l2"], s_l2)):
        n_blocks += 1
        for field in ("target_max_pq", "trim_slope", "trim_offset", "trim_power",
                      "trim_chroma_weight", "trim_saturation_gain", "ms_weight"):
            if rb[field] != sb[field]:
                issues.append(f"l2[{i}].{field} raw={rb[field]} summary={sb[field]}")

    s_l8 = [b for b in sframe["v40"] if isinstance(b, dict) and b.get("level") == 8]
    if len(raw["l8"]) != len(s_l8):
        issues.append(f"l8 count raw={len(raw['l8'])} summary={len(s_l8)}")
    for i, (rb, sb) in enumerate(zip(raw["l8"], s_l8)):
        n_blocks += 1
        for field in ("target_display_index", "length", "trim_slope", "trim_offset",
                      "trim_power", "trim_chroma_weight", "trim_saturation_gain",
                      "ms_weight"):
            if rb[field] != sb[field]:
                issues.append(f"l8[{i}].{field} raw={rb[field]} summary={sb[field]}")
        # Extras present in the summary must match; absent fields must be the
        # libdovi neutral defaults (2048 / 128).
        for field in ("target_mid_contrast", "clip_trim"):
            if field in sb:
                if rb[field] != sb[field]:
                    issues.append(f"l8[{i}].{field} raw={rb[field]} summary={sb[field]}")
            elif rb[field] != 2048:
                issues.append(f"l8[{i}].{field} absent in summary but raw={rb[field]}")
        for prefix, field in (("saturation_vector_field", "satvec"),
                              ("hue_vector_field", "huevec")):
            present = {k: v for k, v in sb.items() if k.startswith(prefix)}
            if present:
                for j in range(6):
                    expect = sb.get(f"{prefix}{j}", sb.get(f"{prefix}0"))
                    if rb[prefix][j] != expect:
                        issues.append(f"l8[{i}].{field}[{j}] raw={rb[prefix][j]} summary={expect}")
            elif any(v != 128 for v in rb[prefix]):
                issues.append(f"l8[{i}].{field} absent in summary but raw={rb[prefix]}")
        # length gating: absent trailing fields must be neutral defaults.
        length = rb["length"]
        if length <= 10 and rb["target_mid_contrast"] != 2048:
            issues.append(f"l8[{i}] length={length} mid={rb['target_mid_contrast']}")
        if length <= 12 and rb["clip_trim"] != 2048:
            issues.append(f"l8[{i}] length={length} clip={rb['clip_trim']}")
        if length <= 13 and any(v != 128 for v in rb["saturation_vector_field"]):
            issues.append(f"l8[{i}] length={length} satvec={rb['saturation_vector_field']}")
        if length <= 19 and any(v != 128 for v in rb["hue_vector_field"]):
            issues.append(f"l8[{i}] length={length} huevec={rb['hue_vector_field']}")
    return issues, n_blocks


def actual_frame_events(probe, frame_index):
    if not probe["per_frame_verbose"]["ok"]:
        return []
    out = []
    for e in probe["per_frame_verbose"]["warnings"]:
        if e["frame_index"] != frame_index:
            continue
        out.append({"code": e["code"], "tid": e["tid"], "flags": e["flags"],
                    "block_count": e["block_count"], "value0": e["value0"],
                    "count": e["count"], "frame_index": e["frame_index"],
                    "frame_end": e["frame_end"]})
    return out


# ---------------------------------------------------------------------------
# 1) Corpus (59 RPUs) vs block_order_summary + independent selection
# ---------------------------------------------------------------------------
def run_corpus():
    summary = json.loads((P1REV / "probe" / "block_order_summary.json").read_text())
    files = sorted((P1REV / "probe" / "rpu").glob("*.rpu")) + \
        sorted((P1REV / "probe" / "crafted").glob("*.rpu"))
    results = []
    total_frames = 0
    total_blocks = 0
    total_issues = 0
    for path in files:
        key = path.stem
        s = summary.get(key)
        if s is None:
            results.append({"name": key, "file": str(path), "error": "missing in summary"})
            continue
        video = len(s["frames"])
        probe = run_probe(path, video)
        (CORPUS_OUT / f"{key}.json").write_text(json.dumps(probe, ensure_ascii=False, indent=1) + "\n")
        issues = []
        blocks = 0
        if not probe["ok"]:
            issues.append(f"timeline error: {probe['error']}")
        else:
            if len(probe["raw"]) != video:
                issues.append(f"raw frames={len(probe['raw'])} expected={video}")
            for fi, sframe in enumerate(s["frames"]):
                total_frames += 1
                raw_issues, nb = compare_raw_vs_summary(key, probe["raw"][fi], sframe)
                blocks += nb
                issues += [f"frame {fi} raw: {x}" for x in raw_issues]
                exp = select_from_summary(sframe)
                act = probe["per_frame_verbose"]["frames"][fi]
                for field in ("trim_source", "selected_tid", "selected_block_index",
                              "selected_block_count", "l2_block_count", "l8_block_count",
                              "warning_mask"):
                    if act[field] != exp[field]:
                        issues.append(f"frame {fi} {field} actual={act[field]} expected={exp[field]}")
                for tf in ("slope", "offset", "power", "chroma_weight", "saturation_gain",
                           "ms_weight"):
                    if act["trim"][tf] != exp["trim"][tf]:
                        issues.append(f"frame {fi} trim.{tf} actual={act['trim'][tf]} "
                                      f"expected={exp['trim'][tf]}")
                a_events = actual_frame_events(probe, fi)
                e_events = exp["events"]
                a_simple = [{"code": e["code"], "tid": e["tid"], "flags": e["flags"],
                             "block_count": e["block_count"], "value0": e["value0"]}
                            for e in a_events]
                if a_simple != e_events:
                    issues.append(f"frame {fi} events actual={a_simple} expected={e_events}")
                for e in a_events:
                    if e["count"] != 1 or e["frame_index"] != e["frame_end"]:
                        issues.append(f"frame {fi} per-frame event not single: {e}")
        total_blocks += blocks
        total_issues += len(issues)
        results.append({"name": key, "file": str(path), "frames": video,
                        "blocks_compared": blocks, "issues": issues,
                        "pass": not issues,
                        "selected": [{"source": f["trim_source"], "tid": f["selected_tid"],
                                      "trim_slope": f["trim"]["slope"],
                                      "trim_offset": f["trim"]["offset"]}
                                     for f in probe["per_frame_verbose"]["frames"]]
                        if probe["ok"] else []})
    return {"total_rpus": len(files), "total_frames": total_frames,
            "total_blocks_compared": total_blocks, "total_issues": total_issues,
            "pass": total_issues == 0, "results": results}


# ---------------------------------------------------------------------------
# 2) cm_offline log / output comparison (31 cases)
# ---------------------------------------------------------------------------
def run_cmlogs():
    script = (P1REV / "scripts" / "run_cm_offline.sh").read_text()
    mapping = re.findall(r"^run\s+(\S+)\s+(\S+)\s*(?:&)?\s*$", script, re.M)
    cases = []
    counts = {}
    for outname, xmlname in mapping:
        rpu = P1REV / "probe" / "rpu" / f"{xmlname}.rpu"
        log = (P1REV / "probe" / "cmlogs" / f"{outname}.log").read_text(errors="replace")
        m = re.search(r"targetId=(\d+)", log)
        official_tid = int(m.group(1)) if m else None
        cmout = P1REV / "probe" / "cmout" / f"{outname}.tif"
        digest = sha256_file(cmout)
        ref = REF_TRIM_BY_HASH.get(digest)
        official_trim_name = ref[0] if ref else "nonstandard"
        official_trim = ref[1] if ref else None
        probe = run_probe(rpu, 1)
        if not probe["ok"]:
            cases.append({"case": outname, "rpu": xmlname, "verdict": "probe_error",
                          "error": probe["error"]})
            counts["probe_error"] = counts.get("probe_error", 0) + 1
            continue
        fr = probe["per_frame_verbose"]["frames"][0]
        codes = [e["code"] for e in actual_frame_events(probe, 0)]
        our_trim = fr["trim"]
        match = official_trim is not None and all(our_trim[k] == official_trim[k]
                                                   for k in our_trim)
        if match:
            verdict = "match"
            reason = "selected trim equals the official cm_offline output trim"
        elif fr["trim_source"] == "L8" and official_tid is not None and \
                fr["selected_tid"] != official_tid:
            verdict = "xml_order_deviation"
            reason = ("official cm_offline uses the first XML L8 TID; DVTrim uses the first "
                      "RPU-bitstream L8 TID (dovi_tool sorts L8 by TID); reference XML must be "
                      "rebuilt in RPU order (P1_design_review §2.1/§2.5)")
        elif 10 in codes:
            if official_trim is None:
                verdict = "official_nonstandard_combination"
                reason = ("official output is not one of the neutral/lift-0.2/lift-0.4 references "
                          "(T16 combination, mechanism unconfirmed); DVTrim selects known T28 or "
                          "neutral + L2_UNKNOWN_TARGET")
            else:
                verdict = "intentional_deviation_unknown_target"
                reason = ("official cm_offline applies non-{1,28,49} L2 targets; DVTrim only "
                          "recognises {2081,2851,3079} and emits L2_UNKNOWN_TARGET (user final "
                          "decision; documented deviation)")
        elif official_trim is None:
            verdict = "official_nonstandard_combination"
            reason = ("official output is not one of the neutral/lift-0.2/lift-0.4 references "
                      "(T16 combination, mechanism unconfirmed)")
        else:
            verdict = "unexpected_mismatch"
            reason = "selected trim differs from official output without a known explanation"
        counts[verdict] = counts.get(verdict, 0) + 1
        cases.append({
            "case": outname, "rpu": xmlname, "verdict": verdict, "reason": reason,
            "official_target_id": official_tid,
            "official_output_sha256": digest,
            "official_trim": official_trim_name,
            "official_trim_values": official_trim,
            "our_source": fr["trim_source"], "our_selected_tid": fr["selected_tid"],
            "our_trim": our_trim, "our_warning_codes": codes,
            "first_rpu_l8_tid": probe["raw"][0]["l8"][0]["target_display_index"]
            if probe["raw"][0]["l8"] else None,
        })
    return {"total": len(mapping), "verdict_counts": counts,
            "pass": counts.get("unexpected_mismatch", 0) == 0 and counts.get("probe_error", 0) == 0,
            "cases": cases}


# ---------------------------------------------------------------------------
# 3) Timeline cases (crafted RPUs + concatenations)
# ---------------------------------------------------------------------------
def run_timeline_cases():
    INP = OUT / "inputs"
    cases = []

    def run(name, path, video, create_mode="per-frame-verbose"):
        d = run_probe(path, video, create_mode)
        (CORPUS_OUT / f"input_{name}.json").write_text(
            json.dumps(d, ensure_ascii=False, indent=1) + "\n")
        return d

    def add(name, video, checks, d, expect_ok, expect_error=None):
        issues = []
        if d["ok"] != expect_ok:
            issues.append(f"ok actual={d['ok']} expected={expect_ok} (error={d['error']!r})")
        if expect_error is not None and d["error"] != expect_error:
            issues.append(f"error actual={d['error']!r} expected={expect_error!r}")
        for label, actual, expected in checks:
            if actual != expected:
                issues.append(f"{label} actual={actual!r} expected={expected!r}")
        cases.append({"name": name, "file": d["file"], "video_frames": video,
                      "ok": d["ok"], "error": d["error"], "pass": not issues,
                      "issues": issues})

    def pf(d):
        return d["per_frame_verbose"]["frames"]

    def pfw(d):
        return d["per_frame_verbose"]["warnings"]

    def codes_for(d, frame_index):
        return [e["code"] for e in pfw(d) if e["frame_index"] == frame_index]

    def agg(d, verbose=False):
        return d["aggregate_verbose"]["warnings"] if verbose else d["aggregate"]["warnings"]

    def agg_codes(d, verbose=False):
        return [e["code"] for e in agg(d, verbose)]

    # --- errors ---
    d = run("no_dm_first", INP / "no_dm_first.rpu", 1)
    add("no_dm_first", 1, [], d, False,
        "RPU frame 0: no DM metadata and no previous frame to inherit")

    d = run("compressed_first", INP / "compressed_first.rpu", 1)
    add("compressed_first", 1, [], d, False,
        "RPU frame 0: compressed DM has no previous base metadata to inherit")

    d = run("corrupt_tail_error", INP / "corrupt_tail.rpu", 2)
    expected = "RPU frame 1: " + d["raw"][1]["parse_error"]
    add("corrupt_tail_error", 2, [("raw[1].parse_error non-empty",
                                   bool(d["raw"][1]["parse_error"]), True)], d, False, expected)

    d = run("empty_nal_first", INP / "empty_nal_first.rpu", 2)
    add("empty_nal_first", 2,
        [("raw[0].parse_error", d["raw"][0]["parse_error"], "empty NAL")], d, False,
        "RPU frame 0: empty NAL")

    # --- no_v40: L2 T1 all-fields trim ---
    d = run("no_v40", INP / "no_v40.rpu", 1)
    f0 = pf(d)[0]
    add("no_v40", 1, [
        ("frames", len(pf(d)), 1),
        ("f0.source", f0["trim_source"], "L2"),
        ("f0.tid", f0["selected_tid"], 1),
        ("f0.slope", f0["trim"]["slope"], 1393),
        ("f0.offset", f0["trim"]["offset"], 2908),
        ("f0.l8_count", f0["l8_block_count"], 0),
        ("f0.warning_mask", f0["warning_mask"], 0),
        ("events", agg_codes(d), []),
    ], d, True)

    # --- no-DM tail: long RPU (video=2) ignores the no-DM NAL ---
    d = run("no_dm_tail_long", INP / "no_dm_tail.rpu", 2)
    add("no_dm_tail_long", 2, [
        ("rpu_nals", d["rpu_nals"], 3),
        ("frames", len(pf(d)), 2),
        ("f1.source", pf(d)[1]["trim_source"], "L8"),
        ("f1.tid", pf(d)[1]["selected_tid"], 28),
        ("f1.slope", pf(d)[1]["trim"]["slope"], 1229),
        ("f1.warning_mask", pf(d)[1]["warning_mask"], 0x24),
        ("agg codes", agg_codes(d), [3, 6]),
    ], d, True)

    # --- no-DM tail: video=3 inherits frame 1 ---
    d = run("no_dm_tail_inherit", INP / "no_dm_tail.rpu", 3)
    add("no_dm_tail_inherit", 3, [
        ("frames", len(pf(d)), 3),
        ("f2.source", pf(d)[2]["trim_source"], "L8"),
        ("f2.tid", pf(d)[2]["selected_tid"], 28),
        ("f2.slope", pf(d)[2]["trim"]["slope"], 1229),
        ("f2.offset", pf(d)[2]["trim"]["offset"], 2867),
        ("f2.has_l5", pf(d)[2]["has_l5"], True),
        ("f2.warning_mask", pf(d)[2]["warning_mask"], 1 << 12),
        ("f2 events", codes_for(d, 2), [13]),
        ("agg verbose codes", agg_codes(d, True), [3, 6, 13]),
        ("agg verbose NO_DM frames", [(e["frame_index"], e["frame_end"], e["count"])
                                       for e in agg(d, True) if e["code"] == 13], [(2, 2, 1)]),
    ], d, True)

    # --- no-DM tail: video=4 adds one padded frame ---
    d = run("no_dm_tail_short", INP / "no_dm_tail.rpu", 4)
    add("no_dm_tail_short", 4, [
        ("frames", len(pf(d)), 4),
        ("f2.warning_mask", pf(d)[2]["warning_mask"], 1 << 12),
        ("f3.warning_mask", pf(d)[3]["warning_mask"], 1 << 0),
        ("f3.source", pf(d)[3]["trim_source"], "L8"),
        ("f3.tid", pf(d)[3]["selected_tid"], 28),
        ("f3.slope", pf(d)[3]["trim"]["slope"], 1229),
        ("f3.has_l5", pf(d)[3]["has_l5"], True),
        ("f2 events", codes_for(d, 2), [13]),
        ("f3 events (only clip-level SHORT_RPU)", codes_for(d, 3), [1]),
        ("SHORT_RPU", [(e["frame_index"], e["frame_end"], e["count"], e["value0"], e["value1"],
                        e["value2"]) for e in agg(d) if e["code"] == 1], [(3, 3, 1, 4, 3, 1)]),
        ("none mode empty", d["none"]["warnings"], []),
    ], d, True)

    # --- compressed DM after independent L2 frame ---
    d = run("concat_l2_plus_compressed", INP / "concat_l2_plus_compressed.rpu", 2)
    f0, f1 = pf(d)[0], pf(d)[1]
    add("concat_l2_plus_compressed", 2, [
        ("f0.source", f0["trim_source"], "L2"),
        ("f0.tid", f0["selected_tid"], 1),
        ("f1.source", f1["trim_source"], "L2"),
        ("f1.tid", f1["selected_tid"], 28),
        ("f1.slope", f1["trim"]["slope"], 1229),
        ("f1.offset", f1["trim"]["offset"], 2867),
        ("f1 events", codes_for(d, 1), [2, 12]),
        ("f0 events", codes_for(d, 0), []),
        ("f1 source_min inherited", f1["source_min_pq"], f0["source_min_pq"]),
        ("f1 source_max inherited", f1["source_max_pq"], f0["source_max_pq"]),
        ("f1 source_diag inherited", f1["source_diagonal"], f0["source_diagonal"]),
        ("f1 ycc inherited", f1["ycc_to_rgb_coef"], f0["ycc_to_rgb_coef"]),
        ("f1 ycc_offset inherited", f1["ycc_to_rgb_offset"], f0["ycc_to_rgb_offset"]),
        ("f1 rgb_to_lms inherited", f1["rgb_to_lms_coef"], f0["rgb_to_lms_coef"]),
        ("f1 L5 local", f1["has_l5"], True),
    ], d, True)

    # --- compressed DM after independent L8 frame ---
    d = run("concat_l8_plus_compressed", INP / "concat_l8_plus_compressed.rpu", 2)
    f0, f1 = pf(d)[0], pf(d)[1]
    add("concat_l8_plus_compressed", 2, [
        ("f0.source", f0["trim_source"], "L8"),
        ("f0.tid", f0["selected_tid"], 1),
        ("f0.slope", f0["trim"]["slope"], 1229),
        ("f0 events", codes_for(d, 0), [6]),
        ("f1.source", f1["trim_source"], "L2"),
        ("f1.tid", f1["selected_tid"], 28),
        ("f1 events", codes_for(d, 1), [2, 12]),
        ("f1 base inherited", f1["source_min_pq"], f0["source_min_pq"]),
        ("f1 ycc inherited", f1["ycc_to_rgb_coef"], f0["ycc_to_rgb_coef"]),
        ("f1 L8 not inherited (L2 present)", f1["l8_block_count"], 1),
    ], d, True)

    # --- no-DM after independent L8 frame ---
    d = run("concat_l8_plus_no_dm", INP / "concat_l8_plus_no_dm.rpu", 2)
    f0, f1 = pf(d)[0], pf(d)[1]
    add("concat_l8_plus_no_dm", 2, [
        ("f0.source", f0["trim_source"], "L8"),
        ("f1.source inherited", f1["trim_source"], "L8"),
        ("f1.tid inherited", f1["selected_tid"], 1),
        ("f1.slope inherited", f1["trim"]["slope"], 1229),
        ("f1.has_l5 inherited", f1["has_l5"], True),
        ("f1 warning_mask", f1["warning_mask"], 1 << 12),
        ("f1 events", codes_for(d, 1), [13]),
    ], d, True)

    # --- no-DM after independent L2 frame ---
    d = run("concat_l2_plus_no_dm", INP / "concat_l2_plus_no_dm.rpu", 2)
    f0, f1 = pf(d)[0], pf(d)[1]
    add("concat_l2_plus_no_dm", 2, [
        ("f1.source inherited", f1["trim_source"], "L2"),
        ("f1.tid inherited", f1["selected_tid"], 1),
        ("f1.slope inherited", f1["trim"]["slope"], 1229),
        ("f1.offset inherited", f1["trim"]["offset"], 2867),
        ("f1.has_l5 inherited", f1["has_l5"], True),
        ("f1 l2_block_count inherited", f1["l2_block_count"], 1),
        ("f1 warning_mask", f1["warning_mask"], 1 << 12),
    ], d, True)

    # --- corrupt tail ignored when video_frames == 1 (long RPU) ---
    d = run("corrupt_tail_ignored", INP / "corrupt_tail.rpu", 1)
    add("corrupt_tail_ignored", 1, [
        ("rpu_nals", d["rpu_nals"], 2),
        ("frames", len(pf(d)), 1),
        ("raw[1].parse_error non-empty", bool(d["raw"][1]["parse_error"]), True),
        ("f0.source", pf(d)[0]["trim_source"], "L2"),
        ("f0.tid", pf(d)[0]["selected_tid"], 1),
        ("agg codes", agg_codes(d), []),
    ], d, True)

    # --- create_ex flow parity (per-frame-verbose and aggregate) ---
    d = run("create_ex_pf", INP / "concat_l2_plus_compressed.rpu", 2, "per-frame-verbose")
    ce = d["create_ex"]
    add("create_ex_per_frame_verbose", 2, [
        ("status", ce["status"], 0),
        ("events equal per_frame_verbose", ce["events"], d["per_frame_verbose"]["warnings"]),
    ], d, True)

    d = run("create_ex_agg", INP / "concat_l2_plus_compressed.rpu", 2, "aggregate")
    ce = d["create_ex"]
    add("create_ex_aggregate", 2, [
        ("status", ce["status"], 0),
        ("events equal aggregate", ce["events"], d["aggregate"]["warnings"]),
    ], d, True)

    d = run("create_ex_error", INP / "no_dm_first.rpu", 1, "aggregate")
    ce = d["create_ex"]
    add("create_ex_error", 1, [
        ("status", ce["status"], 2),
        ("error", ce["error"], "dvt_create_ex: RPU frame 0: no DM metadata and no previous frame to inherit"),
        ("events", ce["events"], []),
    ], d, False, "RPU frame 0: no DM metadata and no previous frame to inherit")

    d = run("create_ex_none", INP / "no_dm_tail.rpu", 4, "none")
    ce = d["create_ex"]
    add("create_ex_none", 4, [
        ("status", ce["status"], 0),
        ("events empty (none suppresses SHORT_RPU)", ce["events"], []),
        ("frames", ce["frames"], 4),
    ], d, True)

    return {"total": len(cases), "pass": all(c["pass"] for c in cases),
            "failed": sum(1 for c in cases if not c["pass"]), "cases": cases}


def main():
    corpus = run_corpus()
    cmlogs = run_cmlogs()
    timeline = run_timeline_cases()
    unit = json.loads((OUT / "unit_results.json").read_text())
    parity_path = OUT / "v110_error_parity.json"
    parity = json.loads(parity_path.read_text()) if parity_path.exists() else None
    results = {
        "task": "P1-B2b offline metadata timeline + selection layer + warning ABI prototype",
        "date": "2026-12-23",
        "unit_tests": unit,
        "corpus": corpus,
        "cmlogs": cmlogs,
        "timeline_cases": timeline,
        "v110_error_parity": parity,
        "summary": {
            "unit": {"total": unit["total"], "failed": unit["failed"]},
            "corpus": {"rpus": corpus["total_rpus"], "frames": corpus["total_frames"],
                       "blocks": corpus["total_blocks_compared"],
                       "issues": corpus["total_issues"], "pass": corpus["pass"]},
            "cmlogs": {"total": cmlogs["total"], "verdicts": cmlogs["verdict_counts"],
                       "pass": cmlogs["pass"]},
            "timeline": {"total": timeline["total"], "failed": timeline["failed"],
                         "pass": timeline["pass"]},
            "v110_parity": {"pass": parity["pass"]} if parity else None,
        },
    }
    (OUT / "corpus_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n")
    (ROOT / "results_p1_b2b_meta.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(results["summary"], ensure_ascii=False, indent=1))
    if corpus["total_issues"] or not cmlogs["pass"] or timeline["failed"] or \
            (parity is not None and not parity["pass"]):
        print("FAILURES present", file=sys.stderr)
        for r in corpus["results"]:
            if r.get("issues"):
                print("corpus", r["name"], r["issues"][:5], file=sys.stderr)
        for c in cmlogs["cases"]:
            if c["verdict"] in ("unexpected_mismatch", "probe_error"):
                print("cmlog", c, file=sys.stderr)
        for c in timeline["cases"]:
            if not c["pass"]:
                print("timeline", c["name"], c["issues"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
