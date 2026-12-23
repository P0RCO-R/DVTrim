# P1-A probe: dovi_tool RPU/JSON block-order evidence

Date: 2026-12-23. Tool: `dovi_tool 2.3.4` (`/home/shad/.local/bin/dovi_tool`).
Inputs: XML from `DVTrim/experiments/v1_2/p0_1b_review/xml/` (P0-1b review).
No production source or git was modified.

Commands used (run from this directory):

```sh
dovi_tool generate -x <case>.xml -o <case>.rpu
dovi_tool export -d all=json=<case>.json <case>.rpu
```

Note: this dovi_tool build writes the export file literally named `json=<case>.json`.

Cases and observations:

| case | XML L2/L8 (document order) | RPU JSON (block order) | finding |
|---|---|---|---|
| `lEightTidOne` | L8 T1=0.4 | v29: L1/L5/L6, no L2; v40: L8 T1 trim_slope=1229 | L8 lives in cmv40; L8Trim lift=0.4 -> 12-bit trim_slope 1229 |
| `lEightFrameOrderB` | frame L8 T28=0.4, T1=0.2 | L8 T1 trim_slope=1638, T28 trim_slope=1229 | RPU L8 order is TID-sorted, not XML order |
| `lEightShotTwentyEightFrameOne` | shot L8 T28=0.4, frame L8 T1=0.2 | L8 T1=1638, T28=1229 | same |
| `twentyEightLiftLEightOneTwo` | L2 T28=0.4 + L8 T1=0.2 | L2 target 2851 slope 1229; L8 T1 slope 1638 | L2 in v29, L8 in v40; both containers present |
| `tidOneLiftTwentyEightNeutral` | L2 T1=0.4, T28=0 | L2 targets 2081 (1229), 2851 (2048) | L2 order target-ascending; TID priority is not order |
| `dupLiftNeutralShot` | shot L2 T1=0.4, T1=0 | one L2 target 2081, neutral | dovi_tool collapses duplicate same-target L2 to the last one |
| `fortyNineLiftLEightOneTwo` | L2 T49=0.4 + L8 T1=0.2 | L2 target 3079 slope 1229; L8 T1 1638 | TID49 -> target_max_pq 3079 |

Conclusion: for DVTrim (which reads RPU), the L8 multi-block "first L8 block TID" rule can only be applied to the RPU bitstream order. dovi_tool writes L8 blocks sorted by `target_display_index`; therefore the original XML document order is not recoverable. The acceptance reference XML (reconstructed from the RPU) must preserve RPU block order for the L8 multi-block cases to match.

`json=l8.json` also shows the v29 container has L1/L5/L6 but no L2 for an L8-only XML; this is why the new bridge must read both cmv29 and cmv40.
