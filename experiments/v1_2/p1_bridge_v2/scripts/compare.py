#!/usr/bin/env python3
"""P1-B2a bridge v2 comparison harness.

Runs the C-ABI caller (build/bridge_v2_dump) over every RPU corpus and compares

  * dvt_rpu_parse_nal_v2 against dovi_tool export JSON (independent ground
    truth): containers, L2/L8 block order and values, counts, L1/L5, base
    fields, L8 length defaults;
  * against probe/block_order_summary.json (second, independent order check);
  * legacy dvt_rpu_parse_nal against v2-derived fields (regression);
  * crafted RPUs (no-DM, no-v40, compressed, no-DM tail) against expectations
    derived from the source RPU (or the spec for no-DM);
  * error cases (empty / truncated / corrupt NAL) old vs new.

Writes out/compare_detail.json and results_p1_bridge_v2.json.
"""

import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, "build", "bridge_v2_dump")
OUT = os.path.join(ROOT, "out")
DUMP_DIR = os.path.join(OUT, "dump")
DV = "/mnt/data/DV"
P1REV = f"{DV}/work/v1_2/p1_design_review"

L2_FIELDS = [
    "target_max_pq",
    "trim_slope",
    "trim_offset",
    "trim_power",
    "trim_chroma_weight",
    "trim_saturation_gain",
    "ms_weight",
]
L8_FIELDS = [
    "target_display_index",
    "length",
    "trim_slope",
    "trim_offset",
    "trim_power",
    "trim_chroma_weight",
    "trim_saturation_gain",
    "ms_weight",
    "target_mid_contrast",
    "clip_trim",
]
SCALAR_FIELDS = [
    "has_dm",
    "dm_compressed",
    "has_v29",
    "has_v40",
    "has_l1",
    "l1_count",
    "has_l5",
    "l5_count",
    "source_min_pq",
    "source_max_pq",
    "source_diagonal",
    "l1_min_pq",
    "l1_max_pq",
    "l1_avg_pq",
    "ycc_to_rgb_coef",
    "ycc_to_rgb_offset",
    "rgb_to_lms_coef",
    "l5_top",
    "l5_bottom",
    "l5_left",
    "l5_right",
    "l2_count",
    "l8_count",
    "l2_overflow",
    "l8_overflow",
    "affected_dm_metadata_id",
    "current_dm_metadata_id",
    "scene_refresh_flag",
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_dump(path):
    r = subprocess.run([HARNESS, "dump", path], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"harness failed on {path}: {r.stderr}")
    return json.loads(r.stdout)


def save_dump(corpus, stem, data):
    d = os.path.join(DUMP_DIR, corpus)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, stem + ".json"), "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)


def chk(diffs, where, field, exp, act):
    if exp != act:
        diffs.append({"where": where, "field": field, "expected": exp, "actual": act})


# --------------------------------------------------------------------------
# Expected values from dovi_tool export JSON
# --------------------------------------------------------------------------

def l8_expected_from_json(b):
    e = {
        "target_display_index": b["target_display_index"],
        "length": b["length"],
        "trim_slope": b["trim_slope"],
        "trim_offset": b["trim_offset"],
        "trim_power": b["trim_power"],
        "trim_chroma_weight": b["trim_chroma_weight"],
        "trim_saturation_gain": b["trim_saturation_gain"],
        "ms_weight": b["ms_weight"],
        # libdovi Default for the fields omitted by the block length.
        "target_mid_contrast": b.get("target_mid_contrast", 2048),
        "clip_trim": b.get("clip_trim", 2048),
        "saturation_vector_field": [b.get(f"saturation_vector_field{i}", 128) for i in range(6)],
        "hue_vector_field": [b.get(f"hue_vector_field{i}", 128) for i in range(6)],
    }
    return e


def l8_presence_violations(blocks):
    out = []
    for b in blocks:
        ln = b["length"]
        exp = {
            "target_mid_contrast": ln > 10,
            "clip_trim": ln > 12,
            "saturation_vector_field": ln > 13,
            "hue_vector_field": ln > 19,
        }
        act = {
            "target_mid_contrast": "target_mid_contrast" in b,
            "clip_trim": "clip_trim" in b,
            "saturation_vector_field": all(
                f"saturation_vector_field{i}" in b for i in range(6)
            ),
            "hue_vector_field": all(f"hue_vector_field{i}" in b for i in range(6)),
        }
        for k in exp:
            if exp[k] != act[k]:
                out.append({"length": ln, "field": k, "expected_present": exp[k], "actual_present": act[k]})
    return out


def expected_from_json(fr):
    """Build a v2-shaped expected dict from one dovi_tool export frame."""
    e = {
        "has_dm": 1 if fr["header"]["vdr_dm_metadata_present_flag"] else 0,
        "dm_compressed": 0,
        "has_v29": 0,
        "has_v40": 0,
        "has_l1": 0,
        "l1_count": 0,
        "has_l5": 0,
        "l5_count": 0,
        "source_min_pq": 0,
        "source_max_pq": 0,
        "source_diagonal": 0,
        "l1_min_pq": 0,
        "l1_max_pq": 0,
        "l1_avg_pq": 0,
        "ycc_to_rgb_coef": [0] * 9,
        "ycc_to_rgb_offset": [0] * 3,
        "rgb_to_lms_coef": [0] * 9,
        "l5_top": 0,
        "l5_bottom": 0,
        "l5_left": 0,
        "l5_right": 0,
        "l2_count": 0,
        "l8_count": 0,
        "l2_overflow": 0,
        "l8_overflow": 0,
        "affected_dm_metadata_id": 0,
        "current_dm_metadata_id": 0,
        "scene_refresh_flag": 0,
        "l2": [],
        "l8": [],
    }
    if not e["has_dm"]:
        return e
    dm = fr.get("vdr_dm_data")
    if dm is None:
        return e
    e["dm_compressed"] = 1 if dm["compressed"] else 0
    e["affected_dm_metadata_id"] = dm["affected_dm_metadata_id"]
    e["current_dm_metadata_id"] = dm["current_dm_metadata_id"]
    e["scene_refresh_flag"] = dm["scene_refresh_flag"]
    e["source_min_pq"] = dm["source_min_pq"]
    e["source_max_pq"] = dm["source_max_pq"]
    e["source_diagonal"] = dm["source_diagonal"]
    e["ycc_to_rgb_coef"] = [dm[f"ycc_to_rgb_coef{i}"] for i in range(9)]
    e["ycc_to_rgb_offset"] = [dm[f"ycc_to_rgb_offset{i}"] for i in range(3)]
    e["rgb_to_lms_coef"] = [dm[f"rgb_to_lms_coef{i}"] for i in range(9)]

    v29 = dm.get("cmv29_metadata")
    v40 = dm.get("cmv40_metadata")
    e["has_v29"] = 1 if v29 is not None else 0
    e["has_v40"] = 1 if v40 is not None else 0
    b29 = v29["ext_metadata_blocks"] if v29 else []
    b40 = v40["ext_metadata_blocks"] if v40 else []
    l1s = [b["Level1"] for b in b29 if "Level1" in b]
    l5s = [b["Level5"] for b in b29 if "Level5" in b]
    l2s = [b["Level2"] for b in b29 if "Level2" in b]
    l8s = [b["Level8"] for b in b40 if "Level8" in b]

    e["has_l1"] = 1 if l1s else 0
    e["l1_count"] = len(l1s)
    e["has_l5"] = 1 if l5s else 0
    e["l5_count"] = len(l5s)
    if l1s:
        e["l1_min_pq"] = l1s[0]["min_pq"]
        e["l1_max_pq"] = l1s[0]["max_pq"]
        e["l1_avg_pq"] = l1s[0]["avg_pq"]
    if l5s:
        e["l5_top"] = l5s[0]["active_area_top_offset"]
        e["l5_bottom"] = l5s[0]["active_area_bottom_offset"]
        e["l5_left"] = l5s[0]["active_area_left_offset"]
        e["l5_right"] = l5s[0]["active_area_right_offset"]
    e["l2"] = [{k: b[k] for k in L2_FIELDS} for b in l2s]
    e["l2_count"] = len(e["l2"])
    e["l8"] = [l8_expected_from_json(b) for b in l8s]
    e["l8_count"] = len(e["l8"])
    return e


def compare_v2_expected(e, v, where):
    diffs = []
    for f in SCALAR_FIELDS:
        chk(diffs, where, f, e[f], v[f])
    if len(e["l2"]) != len(v["l2"]):
        diffs.append({"where": where, "field": "l2.length", "expected": len(e["l2"]), "actual": len(v["l2"])})
    else:
        for i, (eb, vb) in enumerate(zip(e["l2"], v["l2"])):
            for k in L2_FIELDS:
                chk(diffs, f"{where}/l2[{i}]", k, eb[k], vb[k])
    if len(e["l8"]) != len(v["l8"]):
        diffs.append({"where": where, "field": "l8.length", "expected": len(e["l8"]), "actual": len(v["l8"])})
    else:
        for i, (eb, vb) in enumerate(zip(e["l8"], v["l8"])):
            for k in L8_FIELDS:
                chk(diffs, f"{where}/l8[{i}]", k, eb[k], vb[k])
            for k in ("saturation_vector_field", "hue_vector_field"):
                chk(diffs, f"{where}/l8[{i}]", k, eb[k], vb[k])
    return diffs


# --------------------------------------------------------------------------
# block_order_summary.json comparison
# --------------------------------------------------------------------------

def compare_summary(sf, v, where):
    diffs = []
    chk(diffs, where, "has_v29", 1 if sf["has_v29"] else 0, v["has_v29"])
    chk(diffs, where, "has_v40", 1 if sf["has_v40"] else 0, v["has_v40"])
    chk(diffs, where, "scene_refresh_flag", sf["scene_refresh_flag"], v["scene_refresh_flag"])
    l1 = [b for b in sf["v29"] if b.get("level") == "Level1"]
    l5 = [b for b in sf["v29"] if b.get("level") == "Level5"]
    l2 = [b for b in sf["v29"] if isinstance(b.get("level"), int) and b["level"] == 2]
    l8 = [b for b in sf["v40"] if isinstance(b.get("level"), int) and b["level"] == 8]
    chk(diffs, where, "l1_count", len(l1), v["l1_count"])
    chk(diffs, where, "l5_count", len(l5), v["l5_count"])
    chk(diffs, where, "l2_count", len(l2), v["l2_count"])
    chk(diffs, where, "l8_count", len(l8), v["l8_count"])
    if len(l2) == len(v["l2"]):
        for i, (sb, vb) in enumerate(zip(l2, v["l2"])):
            for k in L2_FIELDS:
                chk(diffs, f"{where}/l2[{i}]", k, sb[k], vb[k])
    if len(l8) == len(v["l8"]):
        for i, (sb, vb) in enumerate(zip(l8, v["l8"])):
            for k in L8_FIELDS:
                if k in sb:
                    chk(diffs, f"{where}/l8[{i}]", k, sb[k], vb[k])
            for k in sb:
                if k.startswith("saturation_vector_field") and k[-1].isdigit():
                    chk(diffs, f"{where}/l8[{i}]", k, sb[k], vb["saturation_vector_field"][int(k[-1])])
                if k.startswith("hue_vector_field") and k[-1].isdigit():
                    chk(diffs, f"{where}/l8[{i}]", k, sb[k], vb["hue_vector_field"][int(k[-1])])
    return diffs


# --------------------------------------------------------------------------
# Legacy (v1) vs v2 regression
# --------------------------------------------------------------------------

def compare_old_new(old, v, where):
    diffs = []
    chk(diffs, where, "has_dm", old["has_dm"], v["has_dm"])
    chk(diffs, where, "dm_compressed", old["dm_compressed"], v["dm_compressed"])
    chk(diffs, where, "has_l1", old["has_l1"], v["has_l1"])
    chk(diffs, where, "has_l5", old["has_l5"], v["has_l5"])
    for f in ("source_min_pq", "source_max_pq", "source_diagonal"):
        chk(diffs, where, f, old[f], v[f])
    for f in ("l1_min_pq", "l1_max_pq", "l1_avg_pq"):
        chk(diffs, where, f, old[f], v[f])
    for f in ("ycc_to_rgb_coef", "ycc_to_rgb_offset", "rgb_to_lms_coef"):
        chk(diffs, where, f, old[f], v[f])
    for f in ("l5_top", "l5_bottom", "l5_left", "l5_right"):
        chk(diffs, where, f, old[f], v[f])
    l2_2081 = [b for b in v["l2"] if b["target_max_pq"] == 2081]
    chk(diffs, where, "l2_2081_count", old["l2_2081_count"], len(l2_2081))
    trim_fields = ["trim_slope", "trim_offset", "trim_power", "trim_chroma_weight", "trim_saturation_gain"]
    if l2_2081:
        b = l2_2081[0]
        for f in trim_fields:
            chk(diffs, where, f"first_2081.{f}", old[f], b[f])
        chk(diffs, where, "first_2081.ms_weight", old["ms_weight"], b["ms_weight"])
    else:
        for f in trim_fields:
            chk(diffs, where, f"first_2081.{f}", old[f], 0)
        chk(diffs, where, "first_2081.ms_weight", old["ms_weight"], 0)
    return diffs


def norm_err(msg):
    return msg.replace("dvt_rpu_parse_nal_v2", "dvt_rpu_parse_nal")


# --------------------------------------------------------------------------
# Corpora
# --------------------------------------------------------------------------

CORPORA = [
    {
        "name": "p1_design_review",
        "rpu_dir": f"{P1REV}/probe/rpu",
        "json_dir": f"{P1REV}/probe/json",
        "json_prefix": "",
        "summary": f"{P1REV}/probe/block_order_summary.json",
    },
    {
        "name": "p1_design_review_crafted",
        "rpu_dir": f"{P1REV}/probe/crafted",
        "json_dir": f"{P1REV}/probe/json",
        "json_prefix": "",
        "summary": f"{P1REV}/probe/block_order_summary.json",
    },
    {
        "name": "p0_2",
        "rpu_dir": f"{DV}/DVTrim/experiments/v1_2/p0_2/rpu",
        "json_dir": f"{DV}/DVTrim/experiments/v1_2/p0_2/json",
        "json_prefix": "",
        "summary": None,
    },
    {
        "name": "p0_2_review",
        "rpu_dir": f"{DV}/work/v1_2/p0_2_review/rpu",
        "json_dir": f"{DV}/work/v1_2/p0_2_review/json",
        "json_prefix": "",
        "summary": None,
    },
    {
        "name": "p1_design",
        "rpu_dir": f"{DV}/work/v1_2/p1_design/probe",
        "json_dir": f"{DV}/work/v1_2/p1_design/probe",
        "json_prefix": "json=",
        "summary": None,
    },
    {
        "name": "p0_2_review_probe",
        "rpu_dir": f"{DV}/work/v1_2/p0_2_review/probe",
        "json_dir": None,
        "json_prefix": "",
        "summary": None,
    },
]


def process_corpus(corpus, summary_data):
    name = corpus["name"]
    rpu_dir = corpus["rpu_dir"]
    json_dir = corpus["json_dir"]
    prefix = corpus["json_prefix"]
    files = sorted(f for f in os.listdir(rpu_dir) if f.endswith(".rpu"))
    results = []
    for fn in files:
        path = os.path.join(rpu_dir, fn)
        stem = fn[:-4]
        data = run_dump(path)
        save_dump(name, stem, data)
        entry = {
            "corpus": name,
            "file": fn,
            "sha256": sha256(path),
            "bytes": data["bytes"],
            "nal_count": data["nal_count"],
            "frames": [],
            "json_compared": False,
            "summary_compared": False,
        }
        jframes = None
        if json_dir:
            jp = os.path.join(json_dir, prefix + stem + ".json")
            if os.path.exists(jp):
                with open(jp) as f:
                    jframes = json.load(f)
                entry["json_compared"] = True
                entry["json_sha256"] = sha256(jp)
        sframe = None
        if summary_data is not None:
            s = summary_data.get(stem)
            if s is not None:
                sframe = s["frames"]
                entry["summary_compared"] = True
        for fr in data["frames"]:
            i = fr["index"]
            where = f"{name}/{stem}#{i}"
            fentry = {"index": i, "nal_len": fr["nal_len"]}
            old = fr["old"]
            v2 = fr["v2"]
            fentry["old_rc"] = old["rc"]
            fentry["v2_rc"] = v2["rc"]
            # rc / error comparison
            if old["rc"] != v2["rc"]:
                fentry.setdefault("rc_diffs", []).append(
                    {"old_rc": old["rc"], "v2_rc": v2["rc"], "old_err": old["err"], "v2_err": v2["err"]}
                )
            elif old["rc"] != 0:
                fentry["err_equal_after_name_norm"] = norm_err(old["err"]) == norm_err(v2["err"])
                if not fentry["err_equal_after_name_norm"]:
                    fentry.setdefault("err_diffs", []).append({"old_err": old["err"], "v2_err": v2["err"]})
            if old["rc"] == 0 and v2["rc"] == 0:
                fentry["old_new_compared"] = True
                d = compare_old_new(old["info"], v2["info"], where)
                if d:
                    fentry["old_new_diffs"] = d
                if jframes is not None and i < len(jframes):
                    fentry["json_compared"] = True
                    e = expected_from_json(jframes[i])
                    d2 = compare_v2_expected(e, v2["info"], where)
                    if d2:
                        fentry["json_diffs"] = d2
                    l8s = [
                        b["Level8"]
                        for b in (jframes[i].get("vdr_dm_data") or {}).get("cmv40_metadata", {}).get("ext_metadata_blocks", [])
                        if "Level8" in b
                    ] if (jframes[i].get("vdr_dm_data") or {}).get("cmv40_metadata") else []
                    pv = l8_presence_violations(l8s)
                    if pv:
                        fentry["l8_presence_violations"] = pv
                if sframe is not None and i < len(sframe):
                    fentry["summary_compared"] = True
                    d3 = compare_summary(sframe[i], v2["info"], where)
                    if d3:
                        fentry["summary_diffs"] = d3
            entry["frames"].append(fentry)
        if jframes is not None and len(jframes) != len(data["frames"]):
            entry["frame_count_diff"] = {"json_frames": len(jframes), "rpu_nals": len(data["frames"])}
        if sframe is not None and len(sframe) != len(data["frames"]):
            entry["summary_frame_count_diff"] = {"summary_frames": len(sframe), "rpu_nals": len(data["frames"])}
        results.append(entry)
    return results


# --------------------------------------------------------------------------
# Crafted RPUs (libdovi-written, dovi_tool cannot generate)
# --------------------------------------------------------------------------

def crafted_checks():
    cdir = os.path.join(OUT, "crafted")
    src = {
        "rv_l2_allfields": f"{P1REV}/probe/rpu/rv_l2_allfields.rpu",
        "rv_l2_t28_l8_t1": f"{P1REV}/probe/rpu/rv_l2_t28_l8_t1.rpu",
        "rv_shot2_l8_t28": f"{P1REV}/probe/rpu/rv_shot2_l8_t28.rpu",
    }
    src_dump = {k: run_dump(v) for k, v in src.items()}
    default = {
        "has_dm": 0, "dm_compressed": 0, "has_v29": 0, "has_v40": 0, "has_l1": 0, "l1_count": 0,
        "has_l5": 0, "l5_count": 0, "source_min_pq": 0, "source_max_pq": 0, "source_diagonal": 0,
        "l1_min_pq": 0, "l1_max_pq": 0, "l1_avg_pq": 0, "ycc_to_rgb_coef": [0] * 9,
        "ycc_to_rgb_offset": [0] * 3, "rgb_to_lms_coef": [0] * 9, "l5_top": 0, "l5_bottom": 0,
        "l5_left": 0, "l5_right": 0, "l2_count": 0, "l8_count": 0, "l2_overflow": 0,
        "l8_overflow": 0, "affected_dm_metadata_id": 0, "current_dm_metadata_id": 0,
        "scene_refresh_flag": 0, "l2": [], "l8": [],
    }

    def src_info(key, idx=0):
        return json.loads(json.dumps(src_dump[key]["frames"][idx]["v2"]["info"]))

    expectations = {}
    expectations["no_dm.rpu"] = [json.loads(json.dumps(default))]
    e = src_info("rv_l2_allfields")
    e["has_v40"] = 0
    e["l8_count"] = 0
    e["l8"] = []
    expectations["no_v40.rpu"] = [e]
    e = src_info("rv_l2_t28_l8_t1")
    e["dm_compressed"] = 1
    for f in ("source_min_pq", "source_max_pq", "source_diagonal"):
        e[f] = 0
    e["ycc_to_rgb_coef"] = [0] * 9
    e["ycc_to_rgb_offset"] = [0] * 3
    e["rgb_to_lms_coef"] = [0] * 9
    expectations["compressed.rpu"] = [e]
    expectations["no_dm_tail.rpu"] = [
        src_info("rv_shot2_l8_t28", 0),
        src_info("rv_shot2_l8_t28", 1),
        json.loads(json.dumps(default)),
    ]

    out = []
    for fn, exps in expectations.items():
        path = os.path.join(cdir, fn)
        data = run_dump(path)
        save_dump("crafted_extra", fn[:-4], data)
        entry = {
            "file": fn,
            "sha256": sha256(path),
            "frames": [],
            "expectation": "derived from source RPU (or spec default for no-DM)",
        }
        for i, fr in enumerate(data["frames"]):
            fe = {"index": i, "old_rc": fr["old"]["rc"], "v2_rc": fr["v2"]["rc"]}
            if fr["v2"]["rc"] == 0:
                d = compare_v2_expected(exps[i], fr["v2"]["info"], f"crafted/{fn}#{i}")
                if d:
                    fe["diffs"] = d
                if fr["old"]["rc"] == 0:
                    d2 = compare_old_new(fr["old"]["info"], fr["v2"]["info"], f"crafted/{fn}#{i}")
                    if d2:
                        fe["old_new_diffs"] = d2
            entry["frames"].append(fe)
        out.append(entry)
    return out


# --------------------------------------------------------------------------
# Error cases
# --------------------------------------------------------------------------

def error_checks():
    edir = os.path.join(OUT, "errors")
    os.makedirs(edir, exist_ok=True)
    good = open(f"{P1REV}/probe/rpu/rv_l2_allfields.rpu", "rb").read()
    cases = {
        "empty_nal.bin": b"\x00\x00\x01",
        "valid_then_empty_nal.bin": good + b"\x00\x00\x01",
        "truncated_40b.bin": good[:40],
        "bad_crc.bin": good[: len(good) // 2] + bytes([good[len(good) // 2] ^ 0xFF]) + good[len(good) // 2 + 1 :],
        "bad_start.bin": b"\x00\x00\x01" + bytes(range(30)),
        "short_5b.bin": b"\x00\x00\x01" + b"\x19\x08\x09\x00\x00",
        "garbage_43b.bin": b"\x00\x00\x01" + b"\x19\x08\x09" + bytes(range(40)),
    }
    out = []
    for fn, content in cases.items():
        path = os.path.join(edir, fn)
        with open(path, "wb") as f:
            f.write(content)
        data = run_dump(path)
        save_dump("errors", fn.replace(".bin", ""), data)
        entry = {"file": fn, "bytes": len(content), "frames": []}
        for fr in data["frames"]:
            fe = {
                "index": fr["index"],
                "nal_len": fr["nal_len"],
                "old_rc": fr["old"]["rc"],
                "old_err": fr["old"]["err"],
                "v2_rc": fr["v2"]["rc"],
                "v2_err": fr["v2"]["err"],
                "rc_equal": fr["old"]["rc"] == fr["v2"]["rc"],
                "err_equal_after_name_norm": norm_err(fr["old"]["err"]) == norm_err(fr["v2"]["err"]),
                "info_absent": "info" not in fr["v2"],
            }
            entry["frames"].append(fe)
        out.append(entry)
    return out


# --------------------------------------------------------------------------
# Statistics / special-case evidence
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    os.makedirs(DUMP_DIR, exist_ok=True)
    summary_path = f"{P1REV}/probe/block_order_summary.json"
    summary_data = json.load(open(summary_path))
    details = []
    for corpus in CORPORA:
        print(f"[corpus] {corpus['name']}", file=sys.stderr)
        details.extend(process_corpus(corpus, summary_data if corpus["summary"] else None))
    print("[crafted]", file=sys.stderr)
    crafted = crafted_checks()
    print("[errors]", file=sys.stderr)
    errors = error_checks()

    # ---- aggregate ----
    total_rpus = len(details)
    total_frames = sum(len(e["frames"]) for e in details)
    json_rpus = sum(1 for e in details if e["json_compared"])
    json_frames = sum(len(e["frames"]) for e in details if e["json_compared"])
    summary_rpus = sum(1 for e in details if e["summary_compared"])
    old_new_frames = sum(1 for e in details for fr in e["frames"] if fr.get("old_new_compared"))
    json_frames_actual = sum(1 for e in details for fr in e["frames"] if fr.get("json_compared"))
    summary_frames_actual = sum(1 for e in details for fr in e["frames"] if fr.get("summary_compared"))
    json_diffs = []
    summary_diffs = []
    old_new_diffs = []
    presence_violations = []
    rc_diffs = []
    err_diffs = []
    frame_count_diffs = []
    for e in details:
        if "frame_count_diff" in e:
            frame_count_diffs.append({"corpus": e["corpus"], "file": e["file"], **e["frame_count_diff"]})
        if "summary_frame_count_diff" in e:
            frame_count_diffs.append({"corpus": e["corpus"], "file": e["file"], **e["summary_frame_count_diff"]})
        for fr in e["frames"]:
            w = f"{e['corpus']}/{e['file']}#{fr['index']}"
            if "json_diffs" in fr:
                json_diffs.extend([{**d, "where": w} for d in fr["json_diffs"]])
            if "summary_diffs" in fr:
                summary_diffs.extend([{**d, "where": w} for d in fr["summary_diffs"]])
            if "old_new_diffs" in fr:
                old_new_diffs.extend([{**d, "where": w} for d in fr["old_new_diffs"]])
            if "l8_presence_violations" in fr:
                presence_violations.extend([{**d, "where": w} for d in fr["l8_presence_violations"]])
            if "rc_diffs" in fr:
                rc_diffs.extend([{**d, "where": w} for d in fr["rc_diffs"]])
            if "err_diffs" in fr:
                err_diffs.extend([{**d, "where": w} for d in fr["err_diffs"]])
    crafted_diffs = []
    for e in crafted:
        for fr in e["frames"]:
            if "diffs" in fr:
                crafted_diffs.extend([{**d, "where": f"crafted/{e['file']}#{fr['index']}"} for d in fr["diffs"]])
    crafted_old_new = []
    for e in crafted:
        for fr in e["frames"]:
            if "old_new_diffs" in fr:
                crafted_old_new.extend([{**d, "where": f"crafted/{e['file']}#{fr['index']}"} for d in fr["old_new_diffs"]])

    # ---- observed-value stats from saved dumps (corpus + crafted) ----
    stats = {
        "corpus_rpus": total_rpus,
        "corpus_frames": total_frames,
        "crafted_rpus": len(crafted),
        "crafted_frames": sum(len(e["frames"]) for e in crafted),
        "has_dm_0_frames": 0,
        "has_dm_1_frames": 0,
        "dm_compressed_frames": 0,
        "container_combos": {},
        "l2_count_hist": {},
        "l8_count_hist": {},
        "l1_count_hist": {},
        "l5_count_hist": {},
        "l2_targets_seen": {},
        "l8_tids_seen": {},
        "l8_lengths_seen": {},
        "l2_ms_values": {},
        "l8_ms_values": {},
        "overflow_frames": 0,
        "multi_l8_frames": [],
        "multi_l2_frames": [],
        "duplicate_l2_target_frames": [],
        "duplicate_l8_tid_frames": [],
        "l8_extra_non_neutral_frames": [],
        "v40_absent_frames": [],
        "v29_absent_frames": [],
    }

    def bump(d, k):
        d[str(k)] = d.get(str(k), 0) + 1

    dump_dirs = [(c["name"], os.path.join(DUMP_DIR, c["name"])) for c in CORPORA]
    dump_dirs.append(("crafted_extra", os.path.join(DUMP_DIR, "crafted_extra")))
    for label, ddir in dump_dirs:
        for fn in sorted(os.listdir(ddir)):
            if not fn.endswith(".json"):
                continue
            data = json.load(open(os.path.join(ddir, fn)))
            stem = fn[:-5]
            where = f"{label}/{stem}"
            for fr in data["frames"]:
                if fr["v2"]["rc"] != 0:
                    continue
                v = fr["v2"]["info"]
                stats["has_dm_0_frames" if v["has_dm"] == 0 else "has_dm_1_frames"] += 1
                if v["dm_compressed"]:
                    stats["dm_compressed_frames"] += 1
                combo = f"v29={v['has_v29']},v40={v['has_v40']}"
                stats["container_combos"][combo] = stats["container_combos"].get(combo, 0) + 1
                bump(stats["l2_count_hist"], v["l2_count"])
                bump(stats["l8_count_hist"], v["l8_count"])
                bump(stats["l1_count_hist"], v["l1_count"])
                bump(stats["l5_count_hist"], v["l5_count"])
                if v["l2_overflow"] or v["l8_overflow"]:
                    stats["overflow_frames"] += 1
                if v["has_v29"] == 0:
                    stats["v29_absent_frames"].append(where)
                if v["has_v40"] == 0:
                    stats["v40_absent_frames"].append(where)
                for b in v["l2"]:
                    bump(stats["l2_targets_seen"], b["target_max_pq"])
                    bump(stats["l2_ms_values"], b["ms_weight"])
                for b in v["l8"]:
                    bump(stats["l8_tids_seen"], b["target_display_index"])
                    bump(stats["l8_lengths_seen"], b["length"])
                    bump(stats["l8_ms_values"], b["ms_weight"])
                if v["l8_count"] > 1:
                    stats["multi_l8_frames"].append(
                        {"where": where, "tids": [b["target_display_index"] for b in v["l8"]]}
                    )
                if v["l2_count"] > 1:
                    stats["multi_l2_frames"].append(
                        {"where": where, "targets": [b["target_max_pq"] for b in v["l2"]]}
                    )
                tgts = [b["target_max_pq"] for b in v["l2"]]
                if len(tgts) != len(set(tgts)):
                    stats["duplicate_l2_target_frames"].append({"where": where, "targets": tgts})
                tids = [b["target_display_index"] for b in v["l8"]]
                if len(tids) != len(set(tids)):
                    stats["duplicate_l8_tid_frames"].append({"where": where, "tids": tids})
                for b in v["l8"]:
                    ln = b["length"]
                    non_neutral = (
                        (ln > 10 and b["target_mid_contrast"] != 2048)
                        or (ln > 12 and b["clip_trim"] != 2048)
                        or (ln > 13 and any(x != 128 for x in b["saturation_vector_field"]))
                        or (ln > 19 and any(x != 128 for x in b["hue_vector_field"]))
                    )
                    if non_neutral:
                        stats["l8_extra_non_neutral_frames"].append(
                            {"where": where, "tid": b["target_display_index"], "length": ln}
                        )
    stats["rpus"] = stats["corpus_rpus"] + stats["crafted_rpus"]
    stats["frames"] = stats["corpus_frames"] + stats["crafted_frames"]

    # Per-RPU v2 summary (full v2 struct per frame; raw dumps in out/dump/).
    per_rpu = []
    for label, ddir in dump_dirs:
        for fn in sorted(os.listdir(ddir)):
            if not fn.endswith(".json"):
                continue
            data = json.load(open(os.path.join(ddir, fn)))
            entry = {"corpus": label, "file": fn[:-5] + ".rpu", "frames": []}
            for fr in data["frames"]:
                fe = {"index": fr["index"], "old_rc": fr["old"]["rc"], "v2_rc": fr["v2"]["rc"]}
                if fr["v2"]["rc"] == 0:
                    fe["v2"] = fr["v2"]["info"]
                else:
                    fe["err"] = fr["v2"]["err"]
                entry["frames"].append(fe)
            per_rpu.append(entry)

    # ---- bench ----
    bench_files = [
        f"{P1REV}/probe/rpu/rv_l8_allfields.rpu",
        f"{P1REV}/probe/rpu/rv_l2_allfields.rpu",
        f"{P1REV}/probe/rpu/rv_l2_order_t49_t28_t1.rpu",
        f"{P1REV}/probe/rpu/rv_l8_len25.rpu",
        f"{P1REV}/probe/rpu/rv_l2_nine.rpu",
        f"{P1REV}/probe/rpu/rv_shot2_l8_t28_frame1_t1.rpu",
    ]
    bench = []
    for bf in bench_files:
        reps = []
        for _ in range(3):
            r = subprocess.run([HARNESS, "bench", bf, "2000"], capture_output=True, text=True, check=True)
            reps.append(json.loads(r.stdout))
        bench.append({
            "file": bf,
            "nal_count": reps[0]["nal_count"],
            "iters": reps[0]["iters"],
            "reps": 3,
            "v2_ns_per_nal": min(x["v2_ns_per_nal"] for x in reps),
            "old_ns_per_nal": min(x["old_ns_per_nal"] for x in reps),
        })

    # ---- args ----
    r = subprocess.run([HARNESS, "args"], capture_output=True, text=True, check=True)
    args_result = json.loads(r.stdout)
    r = subprocess.run([HARNESS, "meta"], capture_output=True, text=True, check=True)
    meta = json.loads(r.stdout)

    detail = {
        "corpora": [
            {k: c[k] for k in ("name", "rpu_dir", "json_dir")} for c in CORPORA
        ],
        "files": details,
        "crafted": crafted,
        "errors": errors,
    }
    with open(os.path.join(OUT, "compare_detail.json"), "w") as f:
        json.dump(detail, f, indent=1, sort_keys=True)

    results = {
        "stage": "P1-B2a",
        "bridge": "rpu_bridge/src/lib.rs dvt_rpu_parse_nal_v2 (libdovi 3.3.2)",
        "abi": meta,
        "summary": {
            "rpu_files": total_rpus,
            "frames": total_frames,
            "json_compared_rpus": json_rpus,
            "json_compared_frames": json_frames_actual,
            "summary_compared_rpus": summary_rpus,
            "summary_compared_frames": summary_frames_actual,
            "old_new_compared_frames": old_new_frames,
            "old_new_compared_crafted_frames": sum(
                1 for e in crafted for fr in e["frames"] if fr["old_rc"] == 0 and fr["v2_rc"] == 0
            ),
            "json_field_diffs": len(json_diffs),
            "summary_diffs": len(summary_diffs),
            "old_new_diffs": len(old_new_diffs) + len(crafted_old_new),
            "l8_presence_violations": len(presence_violations),
            "rc_diffs": len(rc_diffs),
            "error_text_diffs_after_name_norm": len(err_diffs),
            "frame_count_diffs": len(frame_count_diffs),
            "crafted_expectation_diffs": len(crafted_diffs),
        },
        "json_diffs": json_diffs,
        "summary_diffs": summary_diffs,
        "old_new_diffs": old_new_diffs + crafted_old_new,
        "l8_presence_violations": presence_violations,
        "rc_diffs": rc_diffs,
        "error_text_diffs": err_diffs,
        "frame_count_diffs": frame_count_diffs,
        "crafted_expectation_diffs": crafted_diffs,
        "stats": stats,
        "per_rpu": per_rpu,
        "errors": errors,
        "args": args_result,
        "bench": bench,
        "crafted": crafted,
        "json_ground_truth": {
            "source": "dovi_tool 2.3.4 export -d all=json (libdovi 3.3.2 semantics)",
            "p1_design_review_json": f"{P1REV}/probe/json",
            "block_order_summary": f"{P1REV}/probe/block_order_summary.json",
        },
    }
    with open(os.path.join(ROOT, "results_p1_bridge_v2.json"), "w") as f:
        json.dump(results, f, indent=1, sort_keys=True)
    print(json.dumps(results["summary"], indent=1))
    if json_diffs[:5]:
        print("sample json diffs:", json.dumps(json_diffs[:5], indent=1))
    if summary_diffs[:5]:
        print("sample summary diffs:", json.dumps(summary_diffs[:5], indent=1))
    if old_new_diffs[:5] or crafted_old_new[:5]:
        print("sample old_new diffs:", json.dumps((old_new_diffs + crafted_old_new)[:5], indent=1))
    if crafted_diffs[:5]:
        print("sample crafted diffs:", json.dumps(crafted_diffs[:5], indent=1))
    if rc_diffs or err_diffs:
        print("rc/err diffs:", json.dumps({"rc": rc_diffs[:5], "err": err_diffs[:5]}, indent=1))


if __name__ == "__main__":
    main()
