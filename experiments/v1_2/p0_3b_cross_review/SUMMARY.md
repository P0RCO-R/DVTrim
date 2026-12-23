# Summary — cm_lut_inverse_fallback (kernel A, LUT1→LUT2 fallback)

- Rule (exact on JIT side): fallback to z0 iff
  `frac(u) <= f32(1e-4)` OR `frac(u) >= f32(0.9999)`, both inclusive.
  f32 constants: 0x38d1b717 = 9.999999747378752e-05, 0x3f7ff972 = 0.9998999834060669.
- u = JIT float32 `fast_ln(1+8c) * 83.4796219`; `frac = u - trunc(u)` in f32.
  JIT u error vs math.log: max 4.23e-4, mean|.| 1.87e-5 (u units). 3/65536 neutral codes
  classify differently vs true-ln reference.
- L/M/S use the same rule and same constants (per-channel independent); 0 mismatches in
  65536 neutral codes x 3 channels (65274/65281/65284 unambiguous) and in the 64x64 mixed probe (192/192).
  Three-channel u may differ slightly (5321/65536 codes differ; max 1.8e-4), no decision disagreement.
- Equality: disasm `vcmpleps` (<=) and `vucomiss+setae` (>=); GDB threshold-patch test:
  threshold==frac -> fallback, one-ULP stricter -> no fallback (low: 0x39000000 vs 0x38ffffff;
  high: 0x3f7ff800 vs 0x3f7ff801).
- Old `idx<0` rule triggers 1/65536 vs frac rule 15/65536 (neutral L) -> not literal.
- Impact: z0 vs LUT2 reverse max |Δz|=0.008083 (code 1098), |ΔI|≈3.47e-6.
- P0-3b `input_exact_v2.py`: 0 mismatch on probe (192 channels), 0/196608 on scan z,
  and its fast_ln frac == JIT frac 0/196608 (max 0.0).
- No end-to-end claim; kernel A only. Full report: REPORT_cm_lut_inverse_fallback.md;
  reproduce: REPRODUCE.md; hashes: SHA256SUMS.
