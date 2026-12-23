set pagination off
set confirm off
set breakpoint pending on
set debuginfod enabled off
set environment CUDA_VISIBLE_DEVICES ""
python
import os
# env var PATCHVAL: "lo_exact:<float>" or "lo_below:<float>" etc.
# We'll patch JIT const pool 0x5060 (low threshold) to the requested float bits before the loop begins.
