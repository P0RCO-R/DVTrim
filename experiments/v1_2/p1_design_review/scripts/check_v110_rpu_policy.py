#!/usr/bin/env python3
"""Call the built 1.1.0 libdvtrim.so dvt_create() on review RPUs to observe
the R05 policy (duplicate 2081 error / no 2081 error / L8 ignored).
Read-only use of DVTrim/build/v110-runtime/libdvtrim.so; no source/git changes.
"""
import ctypes
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = "/mnt/data/DV/DVTrim/build/v110-runtime/libdvtrim.so"
lib = ctypes.CDLL(LIB)
lib.dvt_version.restype = ctypes.c_char_p
lib.dvt_create.restype = ctypes.c_int
lib.dvt_create.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.c_void_p,
                           ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                           ctypes.c_char_p, ctypes.c_size_t]
lib.dvt_destroy.argtypes = [ctypes.c_void_p]

CASES = [
    ("rv_l8_only", "probe/rpu/rv_l8_only.rpu", "L8-only (no L2)"),
    ("rv_l8_tid42", "probe/rpu/rv_l8_tid42.rpu", "L8 T42 only (no L2)"),
    ("rv_l2_only_t28", "probe/rpu/rv_l2_only_t28.rpu", "L2 T28 only"),
    ("rv_l2_t28_l8_t1", "probe/rpu/rv_l2_t28_l8_t1.rpu", "L2 T28 + L8 T1"),
    ("rv_l2_order_t49_t28_t1", "probe/rpu/rv_l2_order_t49_t28_t1.rpu", "L2 T1+T28+T49"),
    ("rv_l2_dup_t1", "probe/rpu/rv_l2_dup_t1.rpu", "L2 T1 twice, dovi_tool collapsed"),
    ("rv_dup_l2_2081", "probe/crafted/rv_dup_l2_2081.rpu", "crafted duplicate L2 2081"),
    ("rv_dup_l8_t1", "probe/crafted/rv_dup_l8_t1.rpu", "crafted duplicate L8 T1 (no L2)"),
    ("rv_l2_t42_only", "probe/rpu/rv_l2_t42_only.rpu", "L2 T42 only"),
    ("rv_l2_t16_only", "probe/rpu/rv_l2_t16_only.rpu", "L2 T16 only"),
]


def main():
    print("lib:", LIB)
    print("dvt_version:", lib.dvt_version().decode())
    for name, rel, desc in CASES:
        path = os.path.join(ROOT, rel).encode()
        clip = ctypes.c_void_p()
        err = ctypes.create_string_buffer(2048)
        rc = lib.dvt_create(path, 1, None, None, ctypes.byref(clip), err, len(err))
        msg = err.value.decode(errors="replace")
        print(f"{name:26s} rc={rc} ok={bool(clip.value)} msg={msg!r}  # {desc}")
        if clip.value:
            lib.dvt_destroy(clip)


if __name__ == "__main__":
    main()
