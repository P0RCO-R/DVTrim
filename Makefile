CXX ?= g++
CXXFLAGS ?= -std=c++20 -O3 -Wall -Wextra -fPIC -pthread -mavx2 -mno-avx512f -fno-fast-math -ffp-contract=off
PYTHON ?= python3

TARGET := libdvtrim.so
GEN_HEADER := build/generated/dvtrim_embedded_data.hpp
GEN_SOURCE := build/generated/dvtrim_embedded_data.cpp
GEN_SCRIPT := scripts/gen_embedded_data.py
DATA_FILES := dv_cm29_data/builtin_lut_65.bin dv_cm29_data/lutobj_0x300.bin

all: $(TARGET)

$(GEN_HEADER) $(GEN_SOURCE): $(GEN_SCRIPT) $(DATA_FILES)
	mkdir -p build/generated
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) $(GEN_SCRIPT) \
		--lut65 dv_cm29_data/builtin_lut_65.bin \
		--ranges dv_cm29_data/lutobj_0x300.bin \
		--header $(GEN_HEADER) --source $(GEN_SOURCE)

$(TARGET): src/planes.cpp src/color.hpp src/export.hpp src/embedded.cpp $(GEN_HEADER) $(GEN_SOURCE) Makefile
	$(CXX) $(CXXFLAGS) -Isrc -Ibuild/generated -shared \
		src/planes.cpp src/embedded.cpp $(GEN_SOURCE) -o $@.tmp
	mv -f $@.tmp $@

clean:
	rm -f $(TARGET) $(TARGET).tmp
	rm -rf build/generated

.PHONY: all clean
