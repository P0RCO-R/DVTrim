# DVTrim 1.2.0: the Makefile only delegates to CMake.
# Example:
#   make BUILD_DIR=/tmp/dvt-build-XXXXXX/build \
#        DVTRIM_OUTPUT_DIR=/tmp/dvt-build-XXXXXX/out \
#        DVTRIM_KOBJ=/path/to/kobj_baseline.bin
BUILD_DIR ?= build/cmake
DVTRIM_OUTPUT_DIR ?= build/out
DVTRIM_KOBJ ?=
CMAKE ?= cmake
CMAKE_ARGS ?=

.PHONY: all configure build clean
all: build

configure:
	@if [ -z "$(strip $(DVTRIM_KOBJ))" ]; then \
		echo "DVTRIM_KOBJ must name a local kernel-object dump (pass DVTRIM_KOBJ=...)" >&2; \
		exit 1; \
	fi
	$(CMAKE) -S . -B "$(BUILD_DIR)" -DCMAKE_BUILD_TYPE=Release \
		-DDVTRIM_OUTPUT_DIR="$(abspath $(DVTRIM_OUTPUT_DIR))" \
		-DDVTRIM_KOBJ="$(abspath $(DVTRIM_KOBJ))" $(CMAKE_ARGS)

build: configure
	$(CMAKE) --build "$(BUILD_DIR)" --config Release

clean:
	$(CMAKE) --build "$(BUILD_DIR)" --target clean
