#!/bin/bash
# Build the P1-B1 scalar core prototype.
# -ffp-contract=off is REQUIRED: the Python reference performs separate float32
# multiply and add in several places (notably M non-fusion in kernel A and the
# two-rounding output quantization in the LUT sampler).  Do not add -ffast-math.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
CXX=${CXX:-g++}
CXXFLAGS=${CXXFLAGS:-"-O2 -std=c++17 -ffp-contract=off -fno-fast-math -Wall -Wextra"}
$CXX $CXXFLAGS -o build/p1_core \
    src/main.cpp src/cm29_params.cpp src/assets.cpp src/tiff_io.cpp src/xml_min.cpp
echo "built build/p1_core"
