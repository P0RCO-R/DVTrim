#!/usr/bin/env python3
"""Extract the report's evidence tables from the saved bridge-v2 dumps."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
DUMP = os.path.join(OUT, "dump")
P1 = os.path.join(DUMP, "p1_design_review")
P1C = os.path.join(DUMP, "p1_design_review_crafted")


def load(corpus, stem):
    return json.load(open(os.path.join(DUMP, corpus, stem + ".json")))


def v2(corpus, stem, frame=0):
    return load(corpus, stem)["frames"][frame]["v2"]["info"]


def jl8(corpus_json_stem, frame=0):
    p = f"/mnt/data/DV/work/v1_2/p1_design_review/probe/json/{corpus_json_stem}.json"
    d = json.load(open(p))
    dm = d[frame].get("vdr_dm_data") or {}
    v40 = dm.get("cmv40_metadata")
    return [b["Level8"] for b in (v40["ext_metadata_blocks"] if v40 else []) if "Level8" in b]


ev = {}

# 1) L8 length defaults
rows = []
for stem in ["rv_l8_allfields", "rv_l8_len12", "rv_l8_len13", "rv_l8_len19", "rv_l8_len25", "rv_l8_extras"]:
    v = v2("p1_design_review", stem)
    for b in v["l8"]:
        j = jl8(stem)[0]
        rows.append({
            "case": stem,
            "length": b["length"],
            "target_mid_contrast": b["target_mid_contrast"],
            "clip_trim": b["clip_trim"],
            "saturation_vector_field": b["saturation_vector_field"],
            "hue_vector_field": b["hue_vector_field"],
            "json_keys": sorted(k for k in j.keys() if k not in (
                "length", "target_display_index", "trim_slope", "trim_offset", "trim_power",
                "trim_chroma_weight", "trim_saturation_gain", "ms_weight")),
        })
ev["l8_length_defaults"] = rows

# 2) ms values
rows = []
for stem in ["rv_l2_ms_minus1", "rv_l2_ms_neg0p5", "rv_l8_ms1p0", "rv_l8_ms_neg0p5",
             "rv_l2_allfields", "rv_l8_allfields", "rv_l2_t16_zero", "rv_l2_t42_zero"]:
    v = v2("p1_design_review", stem)
    rows.append({
        "case": stem,
        "l2_ms": [b["ms_weight"] for b in v["l2"]],
        "l8_ms": [b["ms_weight"] for b in v["l8"]],
    })
ev["ms_values"] = rows

# 3) L8 multi-block order (bitstream order)
rows = []
for corpus, stem in [
    ("p1_design_review", "rv_l8_order_t49_t28_t1"),
    ("p1_design_review", "rv_l8_order_t42_t28_t1"),
    ("p1_design_review", "rv_l8_order_t28_t1"),
    ("p1_design_review", "rv_l8_order_t1_t28"),
    ("p1_design_review", "rv_l8_shot_t28_frame_t1"),
    ("p1_design_review", "rv_l8_t16_t1"),
    ("p1_design_review", "rv_l8_t1_then_t42"),
    ("p1_design_review", "rv_l8_t42_then_t1"),
    ("p1_design_review_crafted", "rv_unsorted_l8_t28_then_t1"),
    ("p1_design_review_crafted", "rv_dup_l8_t1"),
]:
    v = v2(corpus, stem)
    rows.append({
        "case": stem,
        "tids_in_bitstream_order": [b["target_display_index"] for b in v["l8"]],
        "trim_slope": [b["trim_slope"] for b in v["l8"]],
        "length": [b["length"] for b in v["l8"]],
    })
ev["l8_order"] = rows

# 4) L2 order
rows = []
for corpus, stem in [
    ("p1_design_review", "rv_l2_order_t49_t28_t1"),
    ("p1_design_review", "rv_l2_nine"),
    ("p1_design_review", "rv_l2_t16_t1"),
    ("p1_design_review", "rv_l2_t42_t1"),
    ("p1_design_review", "rv_l2_t42_t28"),
    ("p1_design_review", "rv_l2_t37_t28"),
    ("p1_design_review_crafted", "rv_dup_l2_2081"),
]:
    v = v2(corpus, stem)
    rows.append({
        "case": stem,
        "targets_in_bitstream_order": [b["target_max_pq"] for b in v["l2"]],
        "trim_slope": [b["trim_slope"] for b in v["l2"]],
    })
ev["l2_order"] = rows

# 5) target/TID pass-through
rows = []
for stem in ["rv_l2_t16_only", "rv_l2_t42_only", "rv_l2_t37_only", "rv_l2_t16_t1", "rv_l2_t42_t28",
             "rv_l8_t16_only", "rv_l8_tid42", "rv_l8_t37_only", "rv_l8_t27_only",
             "rv_l8_t48_only", "rv_l2_t42_l8_t1", "rv_l2_t42_l8_t1_swapped"]:
    v = v2("p1_design_review", stem)
    rows.append({
        "case": stem,
        "l2_targets": [b["target_max_pq"] for b in v["l2"]],
        "l2_slope": [b["trim_slope"] for b in v["l2"]],
        "l8_tids": [b["target_display_index"] for b in v["l8"]],
        "l8_slope": [b["trim_slope"] for b in v["l8"]],
    })
ev["target_tid_passthrough"] = rows

# 6) container combos
combos = {}
for corpus in ["p1_design_review", "p1_design_review_crafted", "p0_2", "p0_2_review",
               "p1_design", "p0_2_review_probe", "crafted_extra"]:
    d = os.path.join(DUMP, corpus)
    for fn in sorted(os.listdir(d)):
        data = json.load(open(os.path.join(d, fn)))
        for fr in data["frames"]:
            if fr["v2"]["rc"] != 0:
                continue
            v = fr["v2"]["info"]
            key = f"v29={v['has_v29']},v40={v['has_v40']}"
            combos.setdefault(key, {"frames": 0, "examples": []})
            combos[key]["frames"] += 1
            if len(combos[key]["examples"]) < 3:
                combos[key]["examples"].append(f"{corpus}/{fn[:-5]}")
ev["container_combos"] = combos

# 7) shot/frame multi-frame cases
rows = []
for stem in ["rv_shot2_l8_t28", "rv_shot2_l8_t28_frame1_t28", "rv_shot2_l8_t28_frame1_t1",
             "rv_shot2_l2_t28_frame1_t1"]:
    d = load("p1_design_review", stem)
    frs = []
    for fr in d["frames"]:
        v = fr["v2"]["info"]
        frs.append({"frame": fr["index"], "l2_targets": [b["target_max_pq"] for b in v["l2"]],
                    "l2_slope": [b["trim_slope"] for b in v["l2"]],
                    "l8_tids": [b["target_display_index"] for b in v["l8"]],
                    "l8_slope": [b["trim_slope"] for b in v["l8"]]})
    rows.append({"case": stem, "frames": frs})
ev["shot_frame"] = rows

# 8) L8 allfields vs L2 allfields six trims
la = v2("p1_design_review", "rv_l2_allfields")["l2"][0]
ea = v2("p1_design_review", "rv_l8_allfields")["l8"][0]
keys = ["trim_slope", "trim_offset", "trim_power", "trim_chroma_weight", "trim_saturation_gain", "ms_weight"]
ev["allfields_equal"] = {
    "l2": {k: la[k] for k in keys},
    "l8": {k: ea[k] for k in keys},
    "equal": all(la[k] == ea[k] for k in keys),
}

# 9) crafted extras
rows = []
for stem in ["no_dm", "no_v40", "compressed", "no_dm_tail"]:
    d = load("crafted_extra", stem)
    frs = []
    for fr in d["frames"]:
        v = fr["v2"]["info"]
        frs.append({k: v[k] for k in (
            "has_dm", "dm_compressed", "has_v29", "has_v40", "l2_count", "l8_count",
            "source_min_pq", "source_max_pq", "source_diagonal", "affected_dm_metadata_id",
            "current_dm_metadata_id", "scene_refresh_flag")})
    rows.append({"case": stem, "frames": frs})
ev["crafted"] = rows

with open(os.path.join(OUT, "evidence_tables.json"), "w") as f:
    json.dump(ev, f, indent=1, sort_keys=True)

print(json.dumps(ev, indent=1)[:6000])
