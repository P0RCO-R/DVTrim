#!/usr/bin/env python3
"""Summarize probe JSONs (dovi_tool export) into compact order/value evidence."""
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
J = os.path.join(ROOT, "probe", "json")


def block_summary(blocks):
    out = []
    for b in blocks or []:
        lvl, val = next(iter(b.items()))
        if lvl == "Level2":
            out.append({
                "level": 2,
                "target_max_pq": val["target_max_pq"],
                "trim_slope": val["trim_slope"],
                "trim_offset": val["trim_offset"],
                "trim_power": val["trim_power"],
                "trim_chroma_weight": val["trim_chroma_weight"],
                "trim_saturation_gain": val["trim_saturation_gain"],
                "ms_weight": val["ms_weight"],
            })
        elif lvl == "Level8":
            d = {
                "level": 8,
                "length": val["length"],
                "target_display_index": val["target_display_index"],
                "trim_slope": val["trim_slope"],
                "trim_offset": val["trim_offset"],
                "trim_power": val["trim_power"],
                "trim_chroma_weight": val["trim_chroma_weight"],
                "trim_saturation_gain": val["trim_saturation_gain"],
                "ms_weight": val["ms_weight"],
            }
            for k in ("target_mid_contrast", "clip_trim",
                      "saturation_vector_field0", "saturation_vector_field5",
                      "hue_vector_field0", "hue_vector_field5"):
                if k in val:
                    d[k] = val[k]
            out.append(d)
        else:
            out.append({"level": lvl})
    return out


def main():
    ev = {}
    for f in sorted(glob.glob(os.path.join(J, "*.json"))):
        name = os.path.basename(f)[:-5]
        frames = json.load(open(f))
        fr = []
        for d in frames:
            dm = d.get("vdr_dm_data") or {}
            v29 = dm.get("cmv29_metadata")
            v40 = dm.get("cmv40_metadata")
            fr.append({
                "has_v29": v29 is not None,
                "has_v40": v40 is not None,
                "scene_refresh_flag": dm.get("scene_refresh_flag"),
                "v29": block_summary(v29["ext_metadata_blocks"] if v29 else None),
                "v40": block_summary(v40["ext_metadata_blocks"] if v40 else None),
            })
        ev[name] = {"frames": fr}
    out = os.path.join(ROOT, "probe", "block_order_summary.json")
    with open(out, "w") as fh:
        json.dump(ev, fh, indent=1)
    print("wrote", out)
    for name, v in ev.items():
        print("###", name, "frames=", len(v["frames"]))
        for i, fr in enumerate(v["frames"]):
            l2 = [(b["target_max_pq"], b["trim_slope"], b["ms_weight"]) for b in fr["v29"] if b["level"] == 2]
            l8 = [(b["target_display_index"], b["length"], b["trim_slope"], b["ms_weight"]) for b in fr["v40"] if b["level"] == 8]
            v29l = [b["level"] for b in fr["v29"]]
            v40l = [b["level"] for b in fr["v40"]]
            print(f"  f{i} v29={v29l} L2={l2} | v40={v40l} L8={l8}")


if __name__ == "__main__":
    main()
