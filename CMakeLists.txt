cmake_minimum_required(VERSION 3.20)

project(DVTrim VERSION 1.0.0 LANGUAGES CXX)

# Unified native build for GCC, MinGW-w64 and MSVC.
# The runtime library is written next to DVTrim.py (project root) while all
# other build output stays inside the selected out-of-source build directory.

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

find_package(Threads REQUIRED)
find_package(Python3 COMPONENTS Interpreter REQUIRED)

set(DVTRIM_OUTPUT_DIR "${CMAKE_CURRENT_SOURCE_DIR}" CACHE PATH
    "Directory that receives the runtime library (next to DVTrim.py)")

# Fixed LUT inputs embedded into the shared library as read-only byte arrays.
# They are build-time inputs only; the runtime never reads them from disk.
set(DVTRIM_DATA_DIR "${CMAKE_CURRENT_SOURCE_DIR}/dv_cm29_data")
set(DVTRIM_LUT65_BIN "${DVTRIM_DATA_DIR}/builtin_lut_65.bin")
set(DVTRIM_RANGES_BIN "${DVTRIM_DATA_DIR}/lutobj_0x300.bin")
foreach(dvtrim_input IN ITEMS "${DVTRIM_LUT65_BIN}" "${DVTRIM_RANGES_BIN}")
  if(NOT EXISTS "${dvtrim_input}")
    message(FATAL_ERROR
      "Required LUT input for embedding is missing: ${dvtrim_input}. "
      "Place both fixed LUT files in dv_cm29_data/ before configuring.")
  endif()
endforeach()
set(DVTRIM_GEN_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/scripts/gen_embedded_data.py")
set(DVTRIM_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated")
set(DVTRIM_GEN_HEADER "${DVTRIM_GEN_DIR}/dvtrim_embedded_data.hpp")
set(DVTRIM_GEN_SOURCE "${DVTRIM_GEN_DIR}/dvtrim_embedded_data.cpp")

# Write to temporary paths first, then copy only when the content changed so
# an unchanged result keeps its timestamp and dependent objects are not rebuilt.
add_custom_command(
  OUTPUT "${DVTRIM_GEN_HEADER}" "${DVTRIM_GEN_SOURCE}"
  COMMAND "${CMAKE_COMMAND}" -E env "PYTHONDONTWRITEBYTECODE=1"
          "${Python3_EXECUTABLE}" "${DVTRIM_GEN_SCRIPT}"
          --lut65 "${DVTRIM_LUT65_BIN}"
          --ranges "${DVTRIM_RANGES_BIN}"
          --header "${DVTRIM_GEN_HEADER}.tmp"
          --source "${DVTRIM_GEN_SOURCE}.tmp"
  COMMAND "${CMAKE_COMMAND}" -E copy_if_different
          "${DVTRIM_GEN_HEADER}.tmp" "${DVTRIM_GEN_HEADER}"
  COMMAND "${CMAKE_COMMAND}" -E copy_if_different
          "${DVTRIM_GEN_SOURCE}.tmp" "${DVTRIM_GEN_SOURCE}"
  COMMAND "${CMAKE_COMMAND}" -E rm -f
          "${DVTRIM_GEN_HEADER}.tmp" "${DVTRIM_GEN_SOURCE}.tmp"
  DEPENDS "${DVTRIM_GEN_SCRIPT}" "${DVTRIM_LUT65_BIN}" "${DVTRIM_RANGES_BIN}"
  COMMENT "Generating embedded LUT data (size and SHA-256 manifest)"
  VERBATIM)

add_library(dvtrim SHARED
  src/planes.cpp
  src/embedded.cpp
  "${DVTRIM_GEN_HEADER}"
  "${DVTRIM_GEN_SOURCE}")
add_library(DVTrim::dvtrim ALIAS dvtrim)

target_include_directories(dvtrim PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}/src"
  "${DVTRIM_GEN_DIR}")
target_link_libraries(dvtrim PRIVATE Threads::Threads)

if(WIN32)
  target_compile_definitions(dvtrim PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
endif()

# Strict floating point: no fast-math, no FP contraction, no AVX-512.
if(MSVC)
  target_compile_options(dvtrim PRIVATE
    /std:c++20 /O2 /EHsc /arch:AVX2 /fp:precise /permissive- /W4 /utf-8)
  # Ninja passes compile options through directly; keep /fp:precise last so no
  # later default can switch the floating-point model away from precise.
  target_compile_options(dvtrim PRIVATE /fp:precise)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
  target_compile_options(dvtrim PRIVATE
    -O3 -mavx2 -mno-avx512f -fno-fast-math -ffp-contract=off -Wall -Wextra)
  # Repeat the strict floating-point flags last so they always win over -O3.
  target_compile_options(dvtrim PRIVATE -fno-fast-math -ffp-contract=off)
  if(NOT WIN32)
    target_compile_options(dvtrim PRIVATE -fvisibility=hidden)
  endif()
  if(MINGW)
    # Make the DLL independent of MinGW runtime DLLs.
    target_link_options(dvtrim PRIVATE -static)
  endif()
else()
  message(FATAL_ERROR "Unsupported C++ compiler: ${CMAKE_CXX_COMPILER_ID}")
endif()

# Place the shared library (and DLL on Windows) next to DVTrim.py.
# Per-configuration variables prevent multi-config generators from adding a
# configuration subdirectory. Import libraries and PDBs stay in the build tree.
foreach(config DEBUG RELEASE RELWITHDEBINFO MINSIZEREL)
  set_target_properties(dvtrim PROPERTIES
    "RUNTIME_OUTPUT_DIRECTORY_${config}" "${DVTRIM_OUTPUT_DIR}"
    "LIBRARY_OUTPUT_DIRECTORY_${config}" "${DVTRIM_OUTPUT_DIR}")
endforeach()

set_target_properties(dvtrim PROPERTIES
  OUTPUT_NAME dvtrim
  RUNTIME_OUTPUT_DIRECTORY "${DVTRIM_OUTPUT_DIR}"
  LIBRARY_OUTPUT_DIRECTORY "${DVTRIM_OUTPUT_DIR}"
  ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
  PDB_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
  COMPILE_PDB_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")

if(WIN32)
  # Both MSVC and MinGW produce dvtrim.dll without the lib prefix.
  set_target_properties(dvtrim PROPERTIES PREFIX "")
endif()
