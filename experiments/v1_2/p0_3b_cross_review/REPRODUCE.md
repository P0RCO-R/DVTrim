# Reproduce — cm_lut_inverse_fallback

All paths relative to `/mnt/data/DV/work/cm_lut_inverse_fallback` unless noted.
**Every cm_offline run sets `CUDA_VISIBLE_DEVICES=""` and uses `--disable-gpu`; verify the log says
`GPU: none, cmd_line: disable-gpu=true, use CPU for Content Mapping pipeline.` (not just `--disable-gpu`,
which still prints `GPU: cuda` in this container).**

Prerequisites: python3 + numpy (tested 2.5.5), gdb 18.1, `/mnt/data/DV/extracted/cm_offline`
sha256 9d77554a521e457858ee239e45d698505c89293b02829e1462b527da8485a437,
XML `/mnt/data/DV/work/cmtest/neutral_cm29_v205.xml`.

## 1. Find boundary codes (pure python, no cm_offline)
```
python3 scripts/find_probe_codes.py          # logs/find_probe_codes.log
```
NOTE: its `u` uses audit_model `fast_ln` → only a candidate list. The JIT's real u differs
(see report §8); the real boundary evidence comes from the GDB captures below.

## 2. Build the 64x64 probe and run it on CPU
```
python3 scripts/make_probe_tif.py             # data/fallback_probe.tif (sha256 d996fe53…)
CUDA_VISIBLE_DEVICES="" /mnt/data/DV/extracted/cm_offline \
  -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml data/fallback_probe.tif out/probe_neutral.tif \
  --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" --targ 1 --disable-gpu \
  > logs/run_probe_neutral.log 2>&1
grep 'GPU: none' logs/run_probe_neutral.log
```

## 3. GDB capture (hardware breakpoints at JIT base + offsets)
```
gdb -batch -x scripts/probe_capture.gdb /mnt/data/DV/extracted/cm_offline > logs/probe_capture.log 2>&1
```
- finds JITBASE via mprotect(…0x20000, PROT_READ|PROT_EXEC)
- captures at base+0xd30 (fracs), base+0xd58, base+0x11e3 (z)
- writes `data/probe_state.json`, `data/probe_a_row0_planes.npy`, LUT dumps.
Then:
```
python3 scripts/analyze_probe.py > logs/analyze_probe.log        # 192/192 rule agreement
```
(Expected: `channels 192 rule agreement 192 / 192`.)

## 4. Full 65536 neutral-code scan
```
# build 1024x64 image: img[r,c] = r*1024+c  (code 0..65535), one pixel per row/col
# (created by scripts; file data/scanAll.tif, sha256 703a4cef…)
CUDA_VISIBLE_DEVICES="" /mnt/data/DV/extracted/cm_offline \
  -m /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml data/scanAll.tif out/scanAllOut.tif \
  --source-format "rgb bt2020 pq u16 full 1024x64 24fps" \
  --output-format "rgb bt709 gamma_bt1886 u16 full 1024x64 24fps" --targ 1 --disable-gpu \
  > logs/scanAll.log 2>&1
gdb -batch -x scripts/scan_capture.gdb /mnt/data/DV/extracted/cm_offline > logs/scan_capture.log 2>&1
```
- `scan_capture.gdb` writes `data/scan_frac.npy` and `data/scan_z.npy` (131072 = 2 passes; dedupe by pixel).
- **IMPORTANT**: the ordering of the two GDB lists is not aligned (thread scheduling); match by pixel index (dict), not by list position.
- then:
```
python3 scripts/scan_rule_agreement.py > logs/scan_rule_agreement.log    # 0 mismatch per channel
python3 scripts/analyze_scan_full.py   > logs/analyze_scan_full.log     # errors, flips, nearest
```

## 5. Equality-boundary semantics (GDB constant-pool patch)
```
# low threshold slot: pool offset 0x60 (addr = JITBASE-0x2000+0x60)
PATCH_OFF=0x60 PATCH_VAL=0x39000000 gdb -batch -x scripts/patch_threshold_test.gdb \
  /mnt/data/DV/extracted/cm_offline > logs/patch_threshold_0x39000000.log 2>&1   # threshold==frac -> fallback
PATCH_OFF=0x60 PATCH_VAL=0x38ffffff gdb -batch -x scripts/patch_threshold_test.gdb \
  /mnt/data/DV/extracted/cm_offline > logs/patch_threshold_0x38ffffff.log 2>&1   # one ulp below -> no fallback
# high threshold slot 0x5c, images highprobe (code 42785)
PATCH_OFF=0x5c PATCH_VAL=0x3f7ff800 gdb -batch -x scripts/patch_threshold_high.gdb \
  /mnt/data/DV/extracted/cm_offline > logs/patch_threshold_high_0x3f7ff800.log 2>&1
PATCH_OFF=0x5c PATCH_VAL=0x3f7ff801 gdb -batch -x scripts/patch_threshold_high.gdb \
  /mnt/data/DV/extracted/cm_offline > logs/patch_threshold_high_0x3f7ff801.log 2>&1
```
Expected ZFOUND: low 446.2008056640625 (==z0) vs 446.199951171875; high 607.751708984375 (==z0) vs 607.750732421875.

## 6. What NOT re-run / not claimed
- No Dolby external reference; cm_offline itself is the only yardstick.
- Only CM2.9 target1 CPU kernel A; no other target/TID, no GPU path.
- No end-to-end (L2 / YUV420) claim from this directory.
- Model/Max/Bypass: not verified (env vars exist; not evidence).

## 7. Files
- data/: fallback_probe.{tif,json}, scanAll.tif, scan_frac.npy, scan_z.npy, probe_state.json,
  probe_ln_state.json, probe_lut0/1/2.npy, probe_analysis.json, scan_full_analysis.json,
  scan_rule_agreement.json, summary_findings.json, threshold patch images lowprobe/highprobe.tif
- logs/: every command's stdout/stderr (each cm_offline log contains `GPU: none`)
- scripts/: see listing (all Python + GDB scripts)
- out/: cm_offline outputs / GDB-run outputs
- SHA256SUMS: hashes of everything here (except itself)

## 8. P0-3b input_exact_v2 cross-check (added after CROSS_SESSION_REVIEW.md)
```
python3 scripts/verify_v2.py      > logs/verify_v2.log
python3 scripts/verify_v2_frac.py > logs/verify_v2_frac.log
```
Expected:
- `probe_v2_rgb16_to_ipt_max_abs_diff` 0.0 / 0 nonzero; `probe_v2_fallback_flag_mismatches` 0 / 192
- `scan_v2_z_mismatches` 0 / 196608
- `v2_frac_vs_jit_mismatches` 0 / 196608, max_abs_diff 0.0
The v2 module is read from `/mnt/data/DV/work/v1_2/p0_3b_input/input_exact_v2.py` (not copied,
not modified). See REPORT_cm_lut_inverse_fallback.md §12.
