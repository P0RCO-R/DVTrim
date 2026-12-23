#!/usr/bin/env python3
"""Create the P1-B2b timeline test inputs (all under out/inputs/).

These are concatenations/truncations of existing corpus RPUs (read-only) and
the P1-B2a crafted RPUs.  Nothing outside work/v1_2/p1_b2b_meta/ is written.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
P1REV = pathlib.Path("/mnt/data/DV/work/v1_2/p1_design_review/probe")
P1BR = pathlib.Path("/mnt/data/DV/work/v1_2/p1_bridge_v2/out/crafted")
OUT = ROOT / "out" / "inputs"
OUT.mkdir(parents=True, exist_ok=True)


def read(p):
    return p.read_bytes()


def write(name, data):
    (OUT / name).write_bytes(data)
    print(f"{name}: {len(data)} bytes")


rv = lambda name: read(P1REV / "rpu" / f"{name}.rpu")
crafted = lambda name: read(P1BR / f"{name}.rpu")

# 1) compressed DM after an independent frame (base inheritance + local L2/L8/L5).
write("concat_l2_plus_compressed.rpu", rv("rv_l2_lift04_l5") + crafted("compressed"))
write("concat_l8_plus_compressed.rpu", rv("rv_l8_only") + crafted("compressed"))
# 2) no-DM frame after an independent frame (inherit effective metadata incl. L5/trim).
write("concat_l2_plus_no_dm.rpu", rv("rv_l2_lift04_l5") + crafted("no_dm"))
write("concat_l8_plus_no_dm.rpu", rv("rv_l8_only") + crafted("no_dm"))
# 3) damaged second NAL: frame 0 valid, frame 1 truncated.
write("corrupt_tail.rpu", rv("rv_l2_lift04_l5") + rv("rv_l2_allfields")[:12])
# 4) empty NAL first: an extra start code before a valid NAL.
write("empty_nal_first.rpu", b"\x00\x00\x00\x01" + rv("rv_l2_lift04_l5"))
# 5) no-DM first frame (existing crafted input copied for convenience).
write("no_dm_first.rpu", crafted("no_dm"))
write("compressed_first.rpu", crafted("compressed"))
write("no_v40.rpu", crafted("no_v40"))
# 6) no-DM tail (2 valid frames + one no-DM NAL) for long/short/inherit cases.
write("no_dm_tail.rpu", crafted("no_dm_tail"))

print(f"inputs written under {OUT}")
