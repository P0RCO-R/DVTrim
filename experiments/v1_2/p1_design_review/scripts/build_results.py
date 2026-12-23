#!/usr/bin/env python3
"""Build results_p1_design_review.json (machine-readable review result)."""
import hashlib
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = "/mnt/data/DV/work/v1_2/p1_design_review"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    block = json.load(open(os.path.join(ROOT, "probe", "block_order_summary.json")))
    # Compact order tables actually used in the report.
    order_cases = {}
    for name in [
        "rv_l8_order_t49_t28_t1", "rv_l8_order_t42_t28_t1", "rv_l8_order_t28_t1",
        "rv_l8_order_t1_t28", "rv_l8_dup_t28", "rv_l8_shot_t28_frame_t1",
        "rv_shot2_l8_t28", "rv_shot2_l8_t28_frame1_t1", "rv_shot2_l8_t28_frame1_t28",
        "rv_shot2_l2_t28_frame1_t1", "rv_l2_order_t49_t28_t1", "rv_l2_dup_t1",
        "rv_l2_dup_t28_shot_frame", "rv_l2_nine", "rv_l2_t42_only", "rv_l2_t16_only",
        "rv_unsorted_l8_t28_then_t1", "rv_dup_l2_2081", "rv_dup_l8_t1",
        "rv_l2_t42_l8_t1", "rv_l2_t42_l8_t1_swapped",
    ]:
        fr = block[name]["frames"]
        order_cases[name] = [
            {
                "v29_levels": [b["level"] for b in f["v29"]],
                "l2": [[b["target_max_pq"], b["trim_slope"], b["trim_offset"], b["ms_weight"]]
                       for b in f["v29"] if b["level"] == 2],
                "v40_levels": [b["level"] for b in f["v40"]],
                "l8": [[b["target_display_index"], b["length"], b["trim_slope"], b["trim_offset"],
                        b["ms_weight"]] for b in f["v40"] if b["level"] == 8],
            }
            for f in fr
        ]

    cm = {
        "reference_hashes": {
            "refNeutral": "0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093",
            "refLiftTwo (T1 lift=0.2)": "b89b5b45fdd63531c891d6669455d4e91f1791e7a2e3ec4763572bc950e7d91a",
            "refLiftFour (T1 lift=0.4)": "23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125",
        },
        "l8_xml_order_cases": {
            "rv_l8_order_t1_t28 (T1=0.2 first)": "b89b5b45 (0.2; log targetId=1)",
            "rv_l8_order_t28_t1 (T28=0.4 first)": "23ddfecb (0.4; log targetId=28)",
            "rv_l8_shot_t28_frame_t1 (shot T28=0.4, frame T1=0.2)": "23ddfecb (0.4; log targetId=28; shot scanned before frame)",
            "rv_l8_t42_then_t1": "23ddfecb (0.4; log targetId=42)",
            "rv_l8_t1_then_t42": "b89b5b45 (0.2; log targetId=1)",
            "rv_l8_t16_t1": "23ddfecb (0.4; log targetId=16)",
            "rv_l8_tid42 only": "23ddfecb (0.4; T42 trim applied)",
            "rv_l8_t16_only": "23ddfecb (0.4; T16 trim applied)",
            "rv_l8_t27_only / t48_only / t37_only": "23ddfecb (0.4; standard TIDs 27/48/37 applied)",
        },
        "l2_target_selection": {
            "rv_l2_t42_only (T42=0.4)": "23ddfecb (0.4; non-{1,28,49} target applied)",
            "rv_l2_t42_t28 (T42=0.4, T28=0.2)": "23ddfecb (0.4; T42 beats T28, order-independent)",
            "rv_l2_t28_t42 (T28=0.2, T42=0.4)": "23ddfecb (0.4)",
            "rv_l2_t42_t49 (T42=0.2, T49=0.4)": "b89b5b45 (0.2; T42 beats T49)",
            "rv_l2_t49_t42 (T49=0.4, T42=0.2)": "b89b5b45 (0.2)",
            "rv_l2_t42_t28_l8_t1": "23ddfecb (0.4; L2 T42 wins, L8 T1 ignored; both XML orders)",
            "rv_l2_t16_only (T16=0.4)": "61acc58e (distinct from T1 lift=0.4)",
            "rv_l2_t16_t28": "175609d5 (distinct)",
            "rv_l2_t16_t42 / rv_l2_t42_t16": "72439c83 (distinct, order-independent)",
            "rv_l2_t16_t1 / rv_l2_t1_t16": "b89b5b45 (0.2; T1 wins)",
            "rv_l2_t42_t1": "b89b5b45 (0.2; T1 wins)",  # verified: twofortytwothenone.tif
            "rv_l2_t37_only": "23ddfecb (0.4; T37=2000 nit applied)",
            "rv_l2_t37_t28": "b89b5b45 (0.2; T28 2851 beats T37 3388 -> smaller target first)",
            "rv_l2_t16_zero / rv_l2_t42_zero": "0aa7f6dd (neutral)",
        },
        "no_l5_clamp": {
            "rv_l2_lift04_l5": "23ddfecb",
            "rv_l2_lift04_nol5 (XML has no CanvasAspectRatio/ImageAspectRatio -> no L5 element)": "23ddfecb (identical; no trim_offset clamp observed; log: FAIL metadata/xml expected both aspect ratios, validation disabled)",
        },
        "shot_frame_l8": {
            "original XML (shot T28=0.4, frame T1=0.2)": "23ddfecb (0.4)",
            "dovi_tool RPU from same XML": "L8 order T1,T28 -> DVTrim first-L8 rule picks T1=0.2",
            "RPU-order reference XML (T1 then T28)": "b89b5b45 (0.2)",
            "conclusion": "original XML reference != RPU-order reference for shot+frame mixed-TID L8",
        },
    }

    out = {
        "meta": {
            "title": "P1-A design report independent factual review (DVTrim 1.2.0)",
            "date": "2026-12-23",
            "reviewer": "p1-design-review (independent subagent)",
            "reviewed_report": {
                "path": "/mnt/data/DV/work/v1_2/p1_design/REPORT_p1_design.md",
                "sha256": sha256("/mnt/data/DV/work/v1_2/p1_design/REPORT_p1_design.md"),
            },
            "repo_copy": {
                "path": "/mnt/data/DV/DVTrim/docs/v1_2/P1_design.md",
                "sha256": sha256("/mnt/data/DV/DVTrim/docs/v1_2/P1_design.md"),
                "note": "repo copy = work report + 6-line user-decision header (2026-12-23 19:27); body identical",
            },
            "constraints": "No DVTrim source/docs/git modification; all writes under work/v1_2/p1_design_review/; read-only use of cm_offline, dovi_tool, libdovi 3.3.2, 1.1.0 built lib.",
            "labels": ["[官方实测]", "[源码推导]", "[实验假设]", "[尚未确认]"],
        },
        "environment": {
            "dovi_tool": {"path": "/home/shad/.local/bin/dovi_tool", "version": "2.3.4",
                          "sha256": "92bd25917f33c034448690cb674eeb0d21fb3119ab54037d7f3be92873804239"},
            "libdovi_source": "dolby_vision 3.3.2 (~/.cargo/registry/src/index.crates.io-*/dolby_vision-3.3.2)",
            "cm_offline": {"path": "/mnt/data/DV/extracted/cm_offline", "version": "6.0.0-alpha1 (per cm_offline_reverse)",
                           "sha256": "9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437"},
            "v110_lib": "/mnt/data/DV/DVTrim/build/v110-runtime/libdvtrim.so (dvt_version()=1.1.0)",
            "cm_offline_input": {"path": "/mnt/data/DV/work/v1_2/p0_1b_review/input/small.tif",
                                 "sha256": "5d252c9cd3894d937941626bca95db0c81a1267c53fb457d138991ef69ab8afd"},
            "p0_1b_refs": {
                "refNeutral": "0aa7f6dd1874ab0d9e5e01d6e90f947cd07ff2bd492848d67a1a6beb0388e093",
                "refLiftTwo": "b89b5b45fdd63531c891d6669455d4e91f1791e7a2e3ec4763572bc950e7d91a",
                "refLiftFour": "23ddfecbc9e1742c66aa7359cf6a2eae9022a97e648d8526b4259b39ed478125",
            },
            "note_dovi_tool_libdovi": "dovi_tool binary does not embed a libdovi version string; observed messages/behavior match libdovi 3.3.2 source (same sort keys, same validate errors).",
        },
        "claims": [
            {
                "id": 1,
                "claim": "RPU is per-frame: no shot/frame scope in libdovi/RPU; dovi_tool generate materializes shot blocks into every frame; frame-level same-TID replaces; DVTrim can only select from that frame's RPU block list.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "libdovi: DoviRpu/VdrDmData have no shot/frame fields; VideoShot/ShotFrameEdit exist only in rpu/generate.rs.",
                    "generate.rs:155-185: per frame, replace_metadata_block(shot blocks), then frame_edit blocks (same-TID replacement).",
                    "rv_shot2_l8_t28 (shot T28=0.4): both frame 0 and 1 have L8 T28=0.4.",
                    "rv_shot2_l8_t28_frame1_t28: f0 T28 slope 1229 (0.4), f1 T28 slope 1638 (0.2) -> frame replaces shot.",
                    "rv_shot2_l8_t28_frame1_t1: f0 T28 only; f1 T1+T28 (different TID merges).",
                ],
            },
            {
                "id": 2,
                "claim": "L2 has no TID field; TID is inferred from target_max_pq: TID1=2081, TID28=2851 (600 nit), TID49=3079 (1000 nit); L8 TID is explicit target_display_index.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "ExtMetadataBlockLevel2 has target_max_pq + 6 trim fields, no TID; ExtMetadataBlockLevel8 has target_display_index.",
                    "nits_to_pq_12_bit: 100->2081, 600->2851, 1000->3079 (computed with libdovi ST2084 constants).",
                    "rv_l2_order_t49_t28_t1: TID49/T28/T1 in XML -> RPU target_max_pq 2081/2851/3079 (L2 sorted ascending).",
                    "rv_l2_nine: 9 target displays (1,16,18,21,27,28,42,48,49) -> only 5 distinct L2 targets 1787/2081/2112/2851/3079.",
                ],
                "notes": "Mapping is many-to-one: TID27 and TID28 both -> 2851; TID48 and TID49 both -> 3079; TID16/18/21 all -> 1787; TID42 -> 2112; TID37/38 -> 3388. 'TID inferred from target_max_pq' is really a target code, not an injective TID. The design's {1,28,49} subset is a product scope choice; official cm_offline uses other targets (see findings.unknown_targets_cm_offline) and applies L8 trims for TID27/48/37/16/42 as well.",
            },
            {
                "id": 3,
                "claim": "L8Trim and L2 Trim share the same 12-bit encoding; RPU only has trim_slope/offset/power/chroma_weight/saturation_gain/ms_weight; C++ maps 1:1 with no lift/gain conversion; L2 ms_weight is 13-bit signed, L8 ms_weight is 12-bit unsigned.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "xml/parser.rs parse_level2_trim and parse_level8_trim use byte-identical formulas for the six fields.",
                    "rv_l8_allfields (L8Trim 0.4 0.1 0.2 0.3 0.4 0.5) -> slope 1393, offset 2908, power 1676, chroma 2662, sat 2867, ms 3072; rv_l2_allfields (Trim pos3-8 same) -> identical six values.",
                    "lift 0.4 -> trim_slope 1229, trim_offset 2867 (both L2 and L8); lift 0.2 -> 1638/2458; lift 0.6 -> 819/3277.",
                    "L8 ms=1.0 -> 4095; L8 ms=-0.5 -> 1024; L2 ms=-0.5 -> 1024; L2 ms=-1.00048828125 -> -1 (13-bit signed round-trip).",
                    "L2 ms=-1.5 is rejected by libdovi validate: `self.ms_weight >= -1 && <= 4095` (dovi_tool generate error).",
                ],
                "notes": "RPU L8 also carries extras (mid/clip/vectors) and L2 carries target_max_pq; the six trim fields themselves are 1:1. L2 ms parse is 13-bit signed (>4095 -> -8192), but libdovi validate only accepts [-1, 4095]; L8 ms is 12-bit unsigned [0, 4095].",
            },
            {
                "id": 4,
                "claim": "L8 multi-block order: dovi_tool sorts blocks by (level,target) before writing, so L8 is TID-ascending; original XML document order is unrecoverable from RPU; the 'first L8 block TID' rule must use RPU bitstream order; reference XML reconstruction must preserve RPU order. Probe lEightFrameOrderB: XML T28->T1, RPU T1->T28.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "sort_key: L2=(2,target_max_pq), L8=(8,target_display_index); update_extension_block_info() sorts on add/replace; parse() does not sort.",
                    "rv_l8_order_t49_t28_t1: XML [T49=0.4,T28=0.2,T1=0.6] -> RPU [T1(819),T28(1638),T49(1229)].",
                    "rv_l8_order_t42_t28_t1: XML [T42,T28,T1] -> RPU [T1,T28,T42] (numeric ascending).",
                    "rv_l8_dup_t28: XML two T28 (0.4,0.2) -> one T28 slope 1638 (last); dovi_tool collapses duplicate same-TID.",
                    "crafted rv_unsorted_l8_t28_then_t1 (libdovi write, no sort): dovi_tool export preserves [T28(1229), T1(1638)]; libdovi parse keeps bitstream order.",
                    "crafted rv_dup_l2_2081 / rv_dup_l8_t1: duplicate same-target blocks survive parse/export at the end of the container (num_ext_blocks fixed); duplicates are observable in a raw RPU.",
                    "cm_offline on XML: T1 first -> 0.2 (targetId=1); T28 first -> 0.4 (targetId=28); T16 first -> 0.4 (targetId=16); T42 first -> 0.4 (targetId=42). Log line: `2 Level8 trims found at frame 0, using trims for targetId=X`.",
                ],
                "notes": "For dovi_tool-generated RPUs 'first L8 block' == minimum TID; for arbitrary encoders it is the bitstream first block (crafted RPU proves T28 first with T1 present is valid). The rule 'RPU bitstream order' is necessary and correct. Reference XML must be rebuilt from the RPU preserving that order; see findings.shot_frame_l8 for the shot+frame case where the original XML differs from the RPU.",
            },
            {
                "id": 5,
                "claim": "Bridge v2 must read cmv40_metadata: current rpu_bridge/src/lib.rs only iterates DmData::V29; L8 is in DmData::V40 (ALLOWED_BLOCK_LEVELS=[3,8,9,10,11,254]); L8-only RPU v29 usually has L1/L5/L6 and v40 has L3/L8/L9/L11/L254.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "rpu_bridge/src/lib.rs:102 `if let Some(DmData::V29(v29))`; no V40 branch; only target 2081 L2, first block; no L8.",
                    "CmV40DmData::ALLOWED_BLOCK_LEVELS = [3,8,9,10,11,254]; CmV29DmData = [1,2,4,5,6,255].",
                    "rv_l8_only / rv_l8_tid42 / rv_l8_t42_then_t1: v29 = [L1,L5,L6] (no L2), v40 = [L3,L8,L9,L11,L254].",
                    "rv_l2_t28_l8_t1: v29 = [L1,L2(2851),L5,L6], v40 = [L3,L8(T1),L9,L11,L254].",
                ],
                "notes": "DmData::parse always returns Some for v29 when DM is present; v40 is parsed only if >=56 bits remain (DM_DATA_PAYLOAD2_MIN_BITS). The exact v40 block set (L3/L9/L11) comes from dovi_tool/XML defaults; L254 is required by validate (level254_count == 1). Other encoders may omit L3/L9/L11. The bridge v2 must read both containers; old ABI can stay unchanged.",
            },
            {
                "id": 6,
                "claim": "L8 defaults: ExtMetadataBlockLevel8 parse uses Default; missing fields are neutral 2048/128 (not 0); length=10 field presence; ms_weight 12-bit unsigned.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "level8.rs Default: target_mid_contrast/clip_trim 2048, satvec/huevec 128, trims 2048; parse uses `..Default::default()` after the six trims. File header comment 'fields parsed default to zero' is stale.",
                    "harness inspect length=10: mid=2048 clip=2048 satvec=[128 x6] huevec=[128 x6].",
                    "length 12: mid=2253, clip=2048, satvec/huevec=128; length 13: mid=2048, clip=2253; length 19: satvec=[141 x6], huevec=128; length 25: mid=2458, clip=2253, satvec=141, huevec=154.",
                    "JSON export field presence: 10 -> only six trims; 12 -> +mid; 13 -> +clip; 19 -> +satvec; 25 -> +huevec.",
                    "L8 ms=1.0 -> 4095 (max 12-bit); ms=-0.5 -> 1024; validate ms <= 4095.",
                ],
                "notes": "L8 length is determined by the XML parser from which extras are non-neutral (10/12/13/19/25). The design's extras thresholds (length>10 mid, >12 clip, >13 satvec, >19 huevec) match the source and the observations.",
            },
            {
                "id": 7,
                "claim": "1.1.0 conflicts: R05 (duplicate 2081 error, whole-stream no-2081 error, only 2081 accepted, L8 ignored); select_trims clamps trim_offset>2048 to 2048 when no L5 (DEE-specific); 1.1.0 bridge only reads v29.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "cm29_rpu.cpp:168-176/197-201 duplicate 2081 -> error; :219-221 no effective 2081 -> error; copy_extension only accepts l2_2081_count==1.",
                    "dvt_create on 1.1.0 lib: rv_l8_only, rv_l8_tid42, rv_l2_only_t28, rv_l2_t28_l8_t1, rv_l2_t42_only, rv_l2_t16_only -> rc=2 'RPU has no effective L2 block with target_max_pq 2081'.",
                    "dvt_create on crafted rv_dup_l2_2081 -> rc=2 'RPU frame 0: duplicate L2 blocks with target_max_pq 2081 (2 occurrences)'.",
                    "dvt_create on rv_l2_order_t49_t28_t1 (has 2081) -> rc=0.",
                    "cm29_tables.cpp:479-485: `if (!frame.has_l5 && trims.trim_offset > 2048) trims.trim_offset = 2048;`.",
                    "cm_offline on XML with L2 lift=0.4 (trim_offset=2867) and no L5 element: output == with-L5 output (23ddfecb) -> no clamp observed (validation disabled; log reports missing aspect ratios).",
                    "R05 docs: strict 2081, duplicate error, no-2081 reject, intentionally does not simulate official other-target fallback; L8 ignoring is implementation-level (bridge v29 only), not literally in R05 text.",
                ],
                "notes": "C4 (no-L5 clamp) is strongly supported as DEE-specific; the no-L5 fixture still triggered an XML validation FAIL (expected aspect ratios), so a cleaner official fixture is advisable. R05's 'ignores L8' should be worded as an implementation consequence, not an R05 sentence.",
            },
            {
                "id": 8,
                "claim": "Input quantization: 1.1.0 norm_scale=0x37800080 is actually 1/65535 (not 1/65536), consistent with cm_offline code/65535; recommend a test-only RGB16->RGB16 acceptance path.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[官方实测]"],
                "evidence": [
                    "0x37800080 as float32 = 1.5259021893143654e-05; float32(1/65535) = 0x37800080; float32(1/65536) = 0x37800000.",
                    "DVTrim/scripts/gen_cm29_fixed.py:140 bundles norm_scale=0x37800080; tests/native/test_fixed.py:90 asserts it.",
                    "cm_offline_reverse/python/cm_offline_input_exact.py:45,181: INV65535 = F32(1/65535), rgb16 -> F32(F32(int(v)) * INV65535).",
                ],
                "notes": "Scale agreement is confirmed; the remaining YUV420P12->RGB16 fixture/roundtrip and float-vs-quantized-R question is genuinely open (user decision 4: test-only RGB16 first).",
            },
            {
                "id": 9,
                "claim": "65^3 LUT: offset 0x11c44a0, 31-byte header, 3x65^3 uint16, 1,647,750 bytes, sha256 c0ecf235...76bdb3; PQ tables 932/944/1025 float32 (~11.3 KiB).",
                "verdict": "confirmed",
                "labels": ["[官方实测]"],
                "corrections": [
                    "0x11c44a0 is the block start (31-byte header); the 1,647,750-byte payload starts at 0x11c44bf. Reading 1,647,750 bytes at 0x11c44a0 yields sha256 a3423ea4..., not c0ecf235...; the report's §7.1 wording ('offset 0x11c44a0; length 1,647,750; sha256') should be corrected to block offset + header size.",
                ],
                "evidence": [
                    "Header at 0x11c44a0: magic '0066', name 'lipt2rgb ', dims (65,65,65), domain int16 (494,16648,-16648,16648,-16648,16648).",
                    "Payload at 0x11c44a0+31 = 0x11c44bf, 1,647,750 bytes, sha256 c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3 (exact match); 823,875 uint16 values 0..65535.",
                    "cm_offline_reverse/assets/lut0/1/2.npy: 932/944/1025 float32; values match PQ_EOTF(i*1.1/1024) / 930.909*PQ_OETF(...) within float32 error; 2901 floats = 11,604 B ~= 11.33 KiB.",
                ],
            },
            {
                "id": 10,
                "claim": "Output quantization: JIT / cm_offline_lut_verified.py use FMA trunc(fma(v,65535,0.5)); cm29_lut.py uses two-step rounding; scanning LUT values / 2M random values shows no difference; JIT evidence should be authoritative.",
                "verdict": "confirmed",
                "labels": ["[源码推导]", "[独立扫描]", "[既有 JIT 证据]"],
                "evidence": [
                    "cm_offline_lut_verified.py:332-343 quantize_rgb_u16: trunc(fma(x, 65535, 0.5)); docstring cites JIT vfmadd213ps + vcvttps2dq (P0-3a/P0-3b).",
                    "cm29_lut.py:91-92: q = F32(F32(v*65535) + 0.5); trunc(q) (two-step).",
                    "Independent scan (this review): 823,875 LUT values, 2,000,000 random uniform float32, 65,536 k/65535, 65,537 k/65536, 851,955 near (k+0.5)/65535 (+-6 ulp), 851,968 near k/65535 (+-6 ulp) -> 0 differences.",
                ],
                "notes": "JIT FMA evidence is from P0-3a/P0-3b reverse engineering, not re-disassembled here. 'No difference' is empirical (not a proof), but across the tested domain the two agree; C++ should still use a single-rounding FMA to match JIT.",
            },
        ],
        "findings": {
            "l8_order": order_cases,
            "l2_tid_mapping": {
                "nits_to_pq_12_bit": {"48": 1787, "100": 2081, "108": 2112, "600": 2851, "1000": 3079, "2000": 3388},
                "preset_tid_to_code": {"1": 2081, "16/18/21": 1787, "27/28": 2851, "37/38": 3388, "42": 2112, "48/49": 3079},
                "rp_u_l2_sorted_ascending": True,
                "dovi_tool_duplicate_policy": "replace in place (last wins); duplicates collapsed by target_max_pq for L2 and target_display_index for L8",
                "raw_rpu_duplicates_observable": True,
            },
            "l8trim_encoding": {
                "formula_identical": True,
                "example_lift_0p4": {"trim_slope": 1229, "trim_offset": 2867},
                "all_fields_L8_vs_L2": {"trim_slope": 1393, "trim_offset": 2908, "trim_power": 1676,
                                         "trim_chroma_weight": 2662, "trim_saturation_gain": 2867, "ms_weight": 3072},
                "ms_ranges": {"L2_parse": "13-bit signed, validate [-1, 4095]", "L8_parse": "12-bit unsigned, validate [0, 4095]"},
            },
            "l8_defaults_length": {
                "defaults": {"target_mid_contrast": 2048, "clip_trim": 2048, "satvec": 128, "huevec": 128},
                "lengths": {
                    "10": {"mid": 2048, "clip": 2048, "satvec": 128, "huevec": 128},
                    "12": {"mid": 2253, "clip": 2048, "satvec": 128, "huevec": 128},
                    "13": {"mid": 2048, "clip": 2253, "satvec": 128, "huevec": 128},
                    "19": {"mid": 2048, "clip": 2048, "satvec": 141, "huevec": 128},
                    "25": {"mid": 2458, "clip": 2253, "satvec": 141, "huevec": 154},
                },
                "limits": {"L8_max_per_libdovi_validate": 5, "L2_max_per_libdovi_validate": 8},
            },
            "v29_v40": {
                "L8_only": {"v29": ["L1", "L5", "L6"], "v40": ["L3", "L8", "L9", "L11", "L254"]},
                "L2_only": {"v29": ["L1", "L2...", "L5", "L6"], "v40": ["L3", "L9", "L11", "L254"]},
                "mixed": {"v29": ["L1", "L2", "L5", "L6"], "v40": ["L3", "L8", "L9", "L11", "L254"]},
                "v29_always_some_when_dm_present": True,
                "v40_min_remaining_bits": 56,
            },
            "v110_policy": {
                "dvt_version": "1.1.0",
                "L8_only": "rc=2 no effective L2 2081",
                "T28_only": "rc=2 no effective L2 2081",
                "T42_only": "rc=2 no effective L2 2081",
                "T16_only": "rc=2 no effective L2 2081",
                "T28_plus_L8_T1": "rc=2 no effective L2 2081 (L8 ignored)",
                "T1_T28_T49": "rc=0",
                "crafted_duplicate_2081": "rc=2 duplicate L2 blocks with target_max_pq 2081 (2 occurrences)",
                "select_trims_clamp": "src/cm29_tables.cpp:479-485",
                "bridge_reads": "DmData::V29 only",
            },
            "norm_scale": {
                "hex": "0x37800080",
                "float32": 1.5259021893143654e-05,
                "equals_float32_1_over_65535": True,
                "float32_1_over_65536_hex": "0x37800000",
                "cm_offline": "code/65535 (cm_offline_input_exact.py INV65535)",
            },
            "lut65": {
                "block_offset": "0x11c44a0",
                "header_bytes": 31,
                "payload_offset": "0x11c44bf",
                "payload_bytes": 1647750,
                "payload_sha256": "c0ecf235609165ca7593c7f33b324c0f1cf943f260b23de1a27b33406576bdb3",
                "hash_reading_at_block_offset": "a3423ea4df319956ce85a9cf5c7795488c14ab2cbcc551de09a68c464da9553a",
                "header": {"magic": "0066", "name": "lipt2rgb ", "dims": [65, 65, 65],
                           "domain_int16": [494, 16648, -16648, 16648, -16648, 16648]},
            },
            "pq_tables": {"lut0": 932, "lut1": 944, "lut2": 1025, "total_floats": 2901, "bytes": 11604},
            "output_quantization": {
                "fma_impl": "cm_offline_lut_verified.py quantize_rgb_u16",
                "two_step_impl": "cm29_lut.py",
                "scan_differences": 0,
                "scan_sizes": {"lut_values": 823875, "random": 2000000, "k_over_65535": 65536,
                               "k_over_65536": 65537, "near_half_boundary": 851955, "near_integer_boundary": 851968},
            },
            "unknown_targets_cm_offline": {
                "label": "[官方实测]",
                "l2": cm["l2_target_selection"],
                "l8": cm["l8_xml_order_cases"],
                "log_evidence": "CM29ParamsBuilder: N Level8 trims found at frame 0, using trims for targetId=<first XML L8 TID>",
                "conclusion": "Official cm_offline applies L2/L8 trims whose target/TID is outside {1,28,49} to target 1: L2 T42 (108 nit), T37 (2000 nit), T16 (48 nit); L8 TID16/27/37/42/48. For targets above 100 nit, L2 selection is consistent with 'smaller target_max_pq first' (T42 2112 > T28 2851/T49 3079; T28 2851 > T37 3388), independent of XML order. T16 (48 nit) is anomalous: T16 alone and T16 combined with T42/T28 give outputs distinct from any single block, suggesting interpolation/blending across targets [hypothesis, unconfirmed]. Any L2 (even unknown target) disables L8. L8 locks the first block's TID, any TID. The design's L2 {2081,2851,3079} and L8 {1,28,49} subsets are narrower than official; TID27/48 are standard 600/1000-nit target IDs and would be misclassified as unknown by the L8 whitelist.",
            },
            "shot_frame_l8": cm["shot_frame_l8"],
            "no_l5_clamp": cm["no_l5_clamp"],
            "cm_offline_cases": cm,
        },
        "design_review": [
            {
                "topic": "Parallel cm_offline path",
                "opinion": "agree",
                "detail": "1.1.0 policy (duplicate/no-2081 errors, only 2081, L8 ignored) directly conflicts with decision C; a separate path keeps DEE legacy regression intact. Confirmed by 1.1.0 dvt_create tests.",
            },
            {
                "topic": "L8 selection by RPU bitstream order",
                "opinion": "agree, necessary",
                "detail": "dovi_tool RPUs are TID-sorted so 'first' == min TID there, but raw RPUs can be unsorted (crafted T28-first RPU) and libdovi preserves bitstream order. Selecting by blocks_ref() order is the only general rule.",
            },
            {
                "topic": "Reference XML reconstruction order/scope",
                "opinion": "agree with an important addition",
                "detail": "Must preserve RPU order AND flatten shot/frame into one scope. Concrete case: shot T28=0.4 + frame T1=0.2 -> cm_offline on the original XML picks T28 (0.4, targetId=28), while the dovi_tool RPU is [T1,T28] so DVTrim picks T1 (0.2). A reference XML rebuilt in RPU order (T1 then T28) gives 0.2 and matches. If the generator writes shot-level blocks before frame-level blocks, the mismatch returns.",
            },
            {
                "topic": "Unknown L2 targets / unknown L8 TIDs (user decision 2)",
                "opinion": "decision is implementable but is a deliberate deviation from official; define 'unknown' first",
                "detail": "Official cm_offline uses L2 T42/T37/T16 and L8 TID16/27/37/42/48 trims (see findings.unknown_targets_cm_offline). The design's 'unknown -> neutral' will differ for such inputs. The L8 whitelist {1,28,49} is especially narrow: TID27 and T48 are standard 600/1000-nit target IDs and would be misclassified as unknown, yielding neutral instead of the official trim. For L2, when a known TID and a smaller unknown target coexist (e.g., T42 2112 + T28 2851), the design silently picks T28 and emits no L2_UNKNOWN_TARGET warning, while official picks T42 (0.4 vs 0.2). Recommend: (a) define 'unknown' (not in {1,28,49} vs no matching TargetDisplay); (b) L8 accept all known target TIDs (at least 1,16,18,21,27,28,37,38,42,48,49) or use the first block's trim unconditionally; (c) warn whenever any L2 target is outside {1,28,49}; (d) document the deviation in CHANGELOG/README and the acceptance matrix.",
            },
            {
                "topic": "L2 priority wording",
                "opinion": "adjust wording",
                "detail": "P0-1b's 'TID1 > TID28 > TID49' is an observation over {1,28,49}; T42 (108 nit) beats T28/T49 regardless of order, so the rule is target-based, not a fixed TID priority. For the 1.2.0 subset {2081,2851,3079} the behavior matches; document that TID27/28 both map to 2851 and TID48/49 both to 3079 (non-injective).",
            },
            {
                "topic": "Bridge v2",
                "opinion": "agree; add a few notes",
                "detail": "Fields are sufficient (L2/L8 lists in bitstream order, has_v29/v40, DM IDs, counts/overflow, L8 length/extras). Notes: (a) libdovi validate caps L2 at 8 and L8 at 5, so with MAX 16 the overflow flags are unreachable through parse_unspec62_nalu (which validates) - document or use 8/5; (b) v29 is always Some when DM is present, so has_v29 is almost always 1; (c) keep old dvt_rpu_parse_nal ABI untouched - correct; (d) expose enough to let C++ warn on non-{1,28,49} targets (target_max_pq/TID already exposed).",
            },
            {
                "topic": "Warning ABI (dvt_create_ex / dvt_warning_event)",
                "opinion": "agree",
                "detail": "Create-time deterministic events avoid render-time callback threading and keep old dvt_warning ABI intact; aggregate/per-frame/verbose modes are adequate. Clarify: (a) dvt_create_ex with engine=DEE should emit only SHORT_RPU (metadata warnings are offline-only); (b) old dvt_create now defaults to cm_offline - old C callers that do not check dvt_version will silently change output (documented; Python checks); (c) message pointer lifetime already documented.",
            },
            {
                "topic": "Module layout",
                "opinion": "reasonable",
                "detail": "Parallel cm_offline_* files with pure select/params/kernel/LUT split are testable and keep DEE files untouched. Watch: reuse of DEE split_annexb_nals should not couple mutable DEE state; data embedding/distribution of the 65^3 LUT + PQ tables is allowed by user decision 3; DVTRIM_CORE_TESTS_ONLY semantics for offline data need an explicit decision.",
            },
            {
                "topic": "L8 extras / defaults",
                "opinion": "agree",
                "detail": "Thresholds match libdovi length rules; defaults are 2048/128 so comparing against neutral is safe for absent fields; still length-gating as designed is clearer.",
            },
            {
                "topic": "LUT documentation",
                "opinion": "fix wording",
                "detail": "0x11c44a0 is the block start including the 31-byte header; payload at 0x11c44bf. The hash in the report matches the payload, not bytes at 0x11c44a0.",
            },
        ],
        "open_items": [
            "Official cm_offline selection rule for non-{1,28,49} targets (L2 approx. smallest-target-first: T42 > T28/T49, T28 > T37; T16 anomaly; L8 any TID) is not fully characterized; [尚未确认] exact mechanism. Not in 1.2.0 scope per user decision 2, but must be documented as a deviation.",
            "L2 unknown target coexisting with a smaller known target is a silent divergence (no warning under the current algorithm); decide whether to warn. L8 whitelist {1,28,49} would misclassify standard TID27/48 as unknown.",
            "Reference XML generator must flatten shot/frame and preserve RPU order; also needs a TID for L2 targets outside {1,28,49} or must exclude them.",
            "Shot+frame mixed-TID L8 acceptance: use RPU-derived reference, not the original XML (P0-1b lEightShotTwentyEightFrameOne original XML gives 0.4 while the RPU-order rule gives 0.2).",
            "dovi_tool 2.3.4's bundled libdovi version is not verifiable from the binary; behavior matches 3.3.2. Pin/record the version when generating acceptance fixtures.",
            "LUT offset wording (block vs payload) must be corrected before implementation.",
            "No-L5 clamp fixture: the no-L5 XML lacked CanvasAspectRatio/ImageAspectRatio and triggered a metadata validation FAIL (disabled); a cleaner official fixture is advisable for C4 sign-off.",
            "Old C callers of dvt_create without version check will silently get cm_offline output in 1.2.0 (product decision 1).",
            "DVTRIM_CORE_TESTS_ONLY: decide whether offline data is included in the data-free CI mode.",
        ],
        "artifacts": {
            "report": "REPORT_p1_design_review.md",
            "results": "results_p1_design_review.json",
            "scripts": [
                "scripts/make_xml.py",
                "scripts/run_dovi_tool.sh",
                "scripts/analyze_blocks.py",
                "scripts/run_cm_offline.sh",
                "scripts/check_v110_rpu_policy.py",
                "scripts/build_results.py",
                "scripts/rpu_harness/ (Rust harness over libdovi 3.3.2; cargo build --offline --release)",
            ],
            "probe": {
                "xml": "probe/xml/ (newly authored cases; template from P0-1b schema)",
                "rpu": "probe/rpu/ (dovi_tool 2.3.4 generate)",
                "json": "probe/json/ (dovi_tool export)",
                "crafted": "probe/crafted/ (libdovi-written unsorted/duplicate RPUs)",
                "logs": "probe/logs/ (dovi_tool), probe/cmlogs/ (cm_offline)",
                "cmout": "probe/cmout/ (cm_offline RGB16 outputs)",
                "block_order_summary": "probe/block_order_summary.json",
            },
            "sha256sums": "SHA256SUMS",
        },
    }
    path = os.path.join(ROOT, "results_p1_design_review.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print("wrote", path, os.path.getsize(path), "bytes")


if __name__ == "__main__":
    main()
