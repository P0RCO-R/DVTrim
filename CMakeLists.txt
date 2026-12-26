cmake_minimum_required(VERSION 3.20)

project(DVTrim VERSION 1.2.1 LANGUAGES CXX)

# DVTrim 1.2.1 production build for GCC, MinGW-w64 and MSVC.
# Native core: the offline CM 2.9 renderer (src/cm_offline_*.cpp) with the
# bundled 65^3 LUT/PQ data, the legacy DEE renderer (src/cm29_*.cpp) with the
# four fixed tables, both generated into the build tree, and the libdovi RPU
# bridge v2 (Rust static library built by cargo --locked --release into an
# external target directory).
# The shared library keeps the 1.0.0 output name (dvtrim / dvtrim.dll) and
# the DVTRIM_OUTPUT_DIR destination semantics.
#
# Build modes:
#   default: production shared library using the bundled cm29_data/ fixed
#       tables (DVTRIM_KOBJ is optional and overrides them with a local dump)
#       and the bundled offline LUT/PQ data.
#   -DDVTRIM_BUILD_TESTS=ON: production library plus the full native CTest
#       suite (test_tables, test_cache, test_rpu, test_avx2, test_frame and
#       the offline test_offline_* tests).
#   -DDVTRIM_CORE_TESTS_ONLY=ON: data-free core mode for the DEE tables.  No
#       production library is generated, DVTRIM_KOBJ is not needed and the
#       four DEE fixed tables are not generated (no placeholder data is
#       substituted for the real tables).  All cm29 production translation
#       units (including the AVX2 kernel) are compiled into an object
#       library, the Rust bridge is built, and CTest registers test_tables,
#       test_cache and test_rpu.  The offline data comes from the repository
#       cm29_data/ files (no kernel-object dump is needed), so the offline
#       object library and test_offline_* tests are built in this mode too.
#       This option takes precedence over DVTRIM_BUILD_TESTS.

option(DVTRIM_CORE_TESTS_ONLY
  "Build only the data-free native core tests without the production library or fixed tables" OFF)
option(DVTRIM_BUILD_TESTS
  "Build the full native CTest suite alongside the production library" OFF)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

find_package(Threads REQUIRED)
find_package(Python3 3.10 COMPONENTS Interpreter REQUIRED)
find_program(DVTRIM_CARGO_EXECUTABLE NAMES cargo REQUIRED)

set(DVTRIM_OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/runtime" CACHE PATH
    "Directory that receives the runtime library (next to DVTrim.py)")

set(DVTRIM_GEN_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/scripts/gen_cm29_fixed.py")
set(DVTRIM_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated")
set(DVTRIM_GEN_SOURCE "${DVTRIM_GEN_DIR}/cm29_fixed_data.cpp")

# --- Fixed CM 2.9 tables -----------------------------------------------------
# The four fixed tables are bundled in cm29_data/ and are distributed under the
# project owner's LUT distribution rights (see NOTICE.md).  A local
# kernel-object dump can still be supplied with -DDVTRIM_KOBJ=... or the
# DVTRIM_KOBJ environment variable; it overrides the bundled tables and is never
# stored in the repo.  scripts/gen_cm29_fixed.py validates the inputs and writes
# cm29_fixed_data.cpp into the build tree.  DVTRIM_CORE_TESTS_ONLY never
# generates or fakes this data.
set(DVTRIM_DATA_DIR "${CMAKE_CURRENT_SOURCE_DIR}/cm29_data" CACHE PATH
    "Directory with the bundled fixed-table and offline data files")
if(NOT DVTRIM_CORE_TESTS_ONLY)
  set(DVTRIM_KOBJ "" CACHE FILEPATH
      "Optional local kernel-object dump overriding the bundled fixed tables")
  if(NOT DVTRIM_KOBJ AND DEFINED ENV{DVTRIM_KOBJ} AND NOT "$ENV{DVTRIM_KOBJ}" STREQUAL "")
    # Persist the environment value so later reconfigures keep using it.
    set(DVTRIM_KOBJ "$ENV{DVTRIM_KOBJ}" CACHE FILEPATH
        "Optional local kernel-object dump overriding the bundled fixed tables" FORCE)
  endif()
  if(DVTRIM_KOBJ)
    get_filename_component(DVTRIM_KOBJ "${DVTRIM_KOBJ}" ABSOLUTE)
    if(NOT EXISTS "${DVTRIM_KOBJ}" OR IS_DIRECTORY "${DVTRIM_KOBJ}")
      message(FATAL_ERROR "DVTRIM_KOBJ does not name an existing file: ${DVTRIM_KOBJ}")
    endif()
    set(DVTRIM_FIXED_ARGS --kobj "${DVTRIM_KOBJ}")
    set(DVTRIM_FIXED_DEPENDS "${DVTRIM_GEN_SCRIPT}" "${DVTRIM_KOBJ}")
  else()
    get_filename_component(DVTRIM_DATA_DIR "${DVTRIM_DATA_DIR}" ABSOLUTE)
    set(DVTRIM_FIXED_FILES
      "${DVTRIM_DATA_DIR}/t_pq_in.bin"
      "${DVTRIM_DATA_DIR}/t_oetf.bin"
      "${DVTRIM_DATA_DIR}/t_pq_out.bin"
      "${DVTRIM_DATA_DIR}/t_bt1886.bin")
    foreach(_fixed_file IN LISTS DVTRIM_FIXED_FILES)
      if(NOT EXISTS "${_fixed_file}" OR IS_DIRECTORY "${_fixed_file}")
        message(FATAL_ERROR
          "Bundled fixed table is missing: ${_fixed_file}. Pass -DDVTRIM_DATA_DIR "
          "or supply a local dump with -DDVTRIM_KOBJ.")
      endif()
    endforeach()
    set(DVTRIM_FIXED_ARGS --data-dir "${DVTRIM_DATA_DIR}")
    set(DVTRIM_FIXED_DEPENDS "${DVTRIM_GEN_SCRIPT}" ${DVTRIM_FIXED_FILES})
  endif()

  add_custom_command(
    OUTPUT "${DVTRIM_GEN_SOURCE}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${DVTRIM_GEN_DIR}"
    COMMAND "${CMAKE_COMMAND}" -E env "PYTHONDONTWRITEBYTECODE=1"
            "${Python3_EXECUTABLE}" "${DVTRIM_GEN_SCRIPT}"
            ${DVTRIM_FIXED_ARGS}
            --output "${DVTRIM_GEN_SOURCE}"
    DEPENDS ${DVTRIM_FIXED_DEPENDS}
    COMMENT "Generating fixed CM 2.9 tables (cm29_fixed_data.cpp)"
    VERBATIM)
endif()

# --- Offline CM 2.9 data (65^3 LUT, PQ tables, matrices, output constants) ----
# Bundled in cm29_data/ and generated into the build tree by
# scripts/gen_cm_offline_data.py (length and SHA-256 validated).  This data
# never comes from a kernel-object dump, so it is generated in every mode,
# including DVTRIM_CORE_TESTS_ONLY.  The offline engine does not depend on the
# four DEE fixed tables at run time.
set(DVTRIM_OFFLINE_GEN_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/scripts/gen_cm_offline_data.py")
set(DVTRIM_OFFLINE_DATA_SOURCE "${DVTRIM_GEN_DIR}/cm_offline_data.cpp")
set(DVTRIM_OFFLINE_DATA_FILES
  "${DVTRIM_DATA_DIR}/offline_lut4.u16"
  "${DVTRIM_DATA_DIR}/offline_pq.bin"
  "${DVTRIM_DATA_DIR}/offline_mats.bin")
get_filename_component(DVTRIM_DATA_DIR "${DVTRIM_DATA_DIR}" ABSOLUTE)
foreach(_offline_file IN LISTS DVTRIM_OFFLINE_DATA_FILES)
  if(NOT EXISTS "${_offline_file}" OR IS_DIRECTORY "${_offline_file}")
    message(FATAL_ERROR
      "Bundled offline data is missing: ${_offline_file}. Pass -DDVTRIM_DATA_DIR "
      "or restore the cm29_data/ files.")
  endif()
endforeach()
add_custom_command(
  OUTPUT "${DVTRIM_OFFLINE_DATA_SOURCE}"
  COMMAND "${CMAKE_COMMAND}" -E make_directory "${DVTRIM_GEN_DIR}"
  COMMAND "${CMAKE_COMMAND}" -E env "PYTHONDONTWRITEBYTECODE=1"
          "${Python3_EXECUTABLE}" "${DVTRIM_OFFLINE_GEN_SCRIPT}"
          --data-dir "${DVTRIM_DATA_DIR}"
          --output "${DVTRIM_OFFLINE_DATA_SOURCE}"
  DEPENDS "${DVTRIM_OFFLINE_GEN_SCRIPT}" ${DVTRIM_OFFLINE_DATA_FILES}
  COMMENT "Generating offline CM 2.9 data (cm_offline_data.cpp)"
  VERBATIM)

# --- Rust RPU bridge (libdovi) -----------------------------------------------
# cargo always writes to the build-tree target directory (never into
# rpu_bridge/target) and builds the locked dependency set.  Network policy is
# left to the caller's environment (for example CARGO_NET_OFFLINE=true).
set(DVTRIM_RPU_DIR "${CMAKE_CURRENT_SOURCE_DIR}/rpu_bridge")
set(DVTRIM_RPU_TARGET_DIR "${CMAKE_CURRENT_BINARY_DIR}/cargo-target")
if(MSVC)
  set(DVTRIM_RPU_LIB_NAME "dvt_rpu_bridge.lib")
else()
  set(DVTRIM_RPU_LIB_NAME "libdvt_rpu_bridge.a")
endif()
set(DVTRIM_RPU_LIB "${DVTRIM_RPU_TARGET_DIR}/release/${DVTRIM_RPU_LIB_NAME}")
file(GLOB DVTRIM_RPU_SOURCES CONFIGURE_DEPENDS "${DVTRIM_RPU_DIR}/src/*.rs")

add_custom_command(
  OUTPUT "${DVTRIM_RPU_LIB}"
  COMMAND "${CMAKE_COMMAND}" -E env
          "CARGO_TARGET_DIR=${DVTRIM_RPU_TARGET_DIR}"
          "${DVTRIM_CARGO_EXECUTABLE}" build --locked --release
          --manifest-path "${DVTRIM_RPU_DIR}/Cargo.toml"
          --target-dir "${DVTRIM_RPU_TARGET_DIR}"
  DEPENDS "${DVTRIM_RPU_SOURCES}"
          "${DVTRIM_RPU_DIR}/Cargo.toml"
          "${DVTRIM_RPU_DIR}/Cargo.lock"
  COMMENT "Building Rust RPU bridge (cargo build --locked --release)"
  VERBATIM)
add_custom_target(dvtrim_rpu_bridge DEPENDS "${DVTRIM_RPU_LIB}")

# --- Native production translation units -------------------------------------
set(DVTRIM_CM29_SOURCES
  src/cm29_api.cpp
  src/cm29_avx2.cpp
  src/cm29_cache.cpp
  src/cm29_color.cpp
  src/cm29_frame.cpp
  src/cm29_rpu.cpp
  src/cm29_tables.cpp)

# All production TUs are always compiled, in every mode, with the strict
# floating-point and AVX2 flags below.  In DVTRIM_CORE_TESTS_ONLY mode this
# object library is only compiled (never linked into a shared library).
add_library(dvtrim_cm29_objects OBJECT ${DVTRIM_CM29_SOURCES})
target_include_directories(dvtrim_cm29_objects PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}/src"
  "${DVTRIM_GEN_DIR}")
target_compile_definitions(dvtrim_cm29_objects PRIVATE DVTRIM_BUILDING_LIBRARY)

# Strict floating point: no fast-math, no FP contraction, no AVX-512.
if(MSVC)
  target_compile_options(dvtrim_cm29_objects PRIVATE
    /std:c++20 /O2 /EHsc /arch:AVX2 /fp:precise /permissive- /W4 /utf-8 /bigobj)
  # Repeat /fp:precise last so no later default can relax the FP model.
  target_compile_options(dvtrim_cm29_objects PRIVATE /fp:precise)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
  target_compile_options(dvtrim_cm29_objects PRIVATE
    -O3 -mavx2 -mno-avx512f -fno-fast-math -ffp-contract=off -Wall -Wextra)
  # Repeat the strict floating-point flags last so they always win over -O3.
  target_compile_options(dvtrim_cm29_objects PRIVATE -fno-fast-math -ffp-contract=off)
  if(NOT WIN32)
    target_compile_options(dvtrim_cm29_objects PRIVATE -fvisibility=hidden)
  endif()
else()
  message(FATAL_ERROR "Unsupported C++ compiler: ${CMAKE_CXX_COMPILER_ID}")
endif()

# The AVX2 colour kernel is a separate translation unit with explicit FMA/F16C
# code generation and strict floating-point flags; MSVC uses /arch:AVX2.
if(MSVC)
  set_source_files_properties(src/cm29_avx2.cpp PROPERTIES
    COMPILE_OPTIONS "/arch:AVX2;/fp:precise")
elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
  set_source_files_properties(src/cm29_avx2.cpp PROPERTIES
    COMPILE_OPTIONS
    "-mavx2;-mfma;-mf16c;-mno-avx512f;-fno-fast-math;-ffp-contract=off")
endif()

# The offline AVX2 row kernels are a separate translation unit with explicit
# FMA/F16C code generation and strict floating-point flags; MSVC uses
# /arch:AVX2.  This is the only offline TU that needs -mfma/-mf16c.
if(MSVC)
  set_source_files_properties(src/cm_offline_avx2.cpp PROPERTIES
    COMPILE_OPTIONS "/arch:AVX2;/fp:precise")
elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
  set_source_files_properties(src/cm_offline_avx2.cpp PROPERTIES
    COMPILE_OPTIONS
    "-mavx2;-mfma;-mf16c;-mno-avx512f;-fno-fast-math;-ffp-contract=off")
endif()

# --- Offline (CM 2.9 / cm_offline) production translation units ---------------
set(DVTRIM_OFFLINE_SOURCES
  src/cm_offline_avx2.cpp
  src/cm_offline_clip.cpp
  src/cm_offline_frame.cpp
  src/cm_offline_kernels.cpp
  src/cm_offline_lut.cpp
  src/cm_offline_meta.cpp
  src/cm_offline_params.cpp
  src/cm_offline_rpu.cpp)

add_library(dvtrim_offline_objects OBJECT ${DVTRIM_OFFLINE_SOURCES})
target_include_directories(dvtrim_offline_objects PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}/src"
  "${DVTRIM_GEN_DIR}")
target_compile_definitions(dvtrim_offline_objects PRIVATE DVTRIM_BUILDING_LIBRARY)

# Generated offline data (uint16 LUT + float32 PQ tables/matrices/output
# constants).  Compiled as its own object library because it is large.
add_library(dvtrim_offline_data OBJECT "${DVTRIM_OFFLINE_DATA_SOURCE}")
target_include_directories(dvtrim_offline_data PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}/src"
  "${DVTRIM_GEN_DIR}")

# The offline scalar kernels use single-rounding hardware FMA (std::fma)
# and must keep every separate multiply/add (kernel A M channel, LUT output
# quantization, base-curve algebra).  -mfma maps std::fma to vfmadd; the
# strict flags keep every other operation separate and unfused.  The AVX2 row
# kernels live in cm_offline_avx2.cpp (source properties above) and mirror the
# scalar sequence bit for bit.
if(MSVC)
  target_compile_options(dvtrim_offline_objects PRIVATE
    /std:c++20 /O2 /EHsc /arch:AVX2 /fp:precise /permissive- /W4 /utf-8 /bigobj)
  target_compile_options(dvtrim_offline_objects PRIVATE /fp:precise)
  target_compile_options(dvtrim_offline_data PRIVATE
    /std:c++20 /O2 /EHsc /fp:precise /permissive- /W4 /utf-8 /bigobj)
  target_compile_options(dvtrim_offline_data PRIVATE /fp:precise)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
  target_compile_options(dvtrim_offline_objects PRIVATE
    -O3 -mavx2 -mfma -mno-avx512f -fno-fast-math -ffp-contract=off -Wall -Wextra)
  target_compile_options(dvtrim_offline_objects PRIVATE
    -fno-fast-math -ffp-contract=off)
  target_compile_options(dvtrim_offline_data PRIVATE
    -O2 -fno-fast-math -ffp-contract=off -Wall -Wextra)
  if(NOT WIN32)
    target_compile_options(dvtrim_offline_objects PRIVATE -fvisibility=hidden)
  endif()
else()
  message(FATAL_ERROR "Unsupported C++ compiler: ${CMAKE_CXX_COMPILER_ID}")
endif()

# --- Production shared library -----------------------------------------------
if(NOT DVTRIM_CORE_TESTS_ONLY)
  # --- Native VapourSynth 4 filter adapter -----------------------------------
  # The adapter is compiled only into the production shared library.  It uses
  # the vendored VapourSynth 4 plugin headers (API 4.0 by default) and the
  # same C++20/AVX2/strict floating-point flags as the native core.  No
  # VapourSynth link dependency is added: the VSAPI function table is supplied
  # by the host core when the plugin is loaded.
  add_library(dvtrim_vs_objects OBJECT src/dvtrim_vs.cpp)
  target_include_directories(dvtrim_vs_objects PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src"
    "${CMAKE_CURRENT_SOURCE_DIR}/third_party/vapoursynth"
    "${DVTRIM_GEN_DIR}")
  target_compile_definitions(dvtrim_vs_objects PRIVATE DVTRIM_BUILDING_LIBRARY)
  if(MSVC)
    target_compile_options(dvtrim_vs_objects PRIVATE
      /std:c++20 /O2 /EHsc /arch:AVX2 /fp:precise /permissive- /W4 /utf-8 /bigobj)
    target_compile_options(dvtrim_vs_objects PRIVATE /fp:precise)
  elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
    target_compile_options(dvtrim_vs_objects PRIVATE
      -O3 -mavx2 -mno-avx512f -fno-fast-math -ffp-contract=off -Wall -Wextra)
    target_compile_options(dvtrim_vs_objects PRIVATE -fno-fast-math -ffp-contract=off)
    if(NOT WIN32)
      target_compile_options(dvtrim_vs_objects PRIVATE -fvisibility=hidden)
    endif()
  else()
    message(FATAL_ERROR "Unsupported C++ compiler: ${CMAKE_CXX_COMPILER_ID}")
  endif()
  if(WIN32)
    target_compile_definitions(dvtrim_vs_objects PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
  endif()

  add_library(dvtrim_fixed OBJECT "${DVTRIM_GEN_SOURCE}")
  target_include_directories(dvtrim_fixed PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
  add_library(dvtrim SHARED
    $<TARGET_OBJECTS:dvtrim_cm29_objects>
    $<TARGET_OBJECTS:dvtrim_offline_objects>
    $<TARGET_OBJECTS:dvtrim_offline_data>
    $<TARGET_OBJECTS:dvtrim_vs_objects>
    $<TARGET_OBJECTS:dvtrim_fixed>)
  add_library(DVTrim::dvtrim ALIAS dvtrim)
  add_dependencies(dvtrim dvtrim_rpu_bridge)
  add_custom_target(dvtrim_runtime ALL
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different
            "${CMAKE_CURRENT_SOURCE_DIR}/DVTrim.py" "$<TARGET_FILE_DIR:dvtrim>/DVTrim.py"
    DEPENDS dvtrim
    VERBATIM)

  target_include_directories(dvtrim PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src"
    "${CMAKE_CURRENT_SOURCE_DIR}/third_party/vapoursynth"
    "${DVTRIM_GEN_DIR}")
  target_link_libraries(dvtrim PRIVATE Threads::Threads "${DVTRIM_RPU_LIB}")

  if(UNIX AND NOT APPLE)
    target_link_libraries(dvtrim PRIVATE ${CMAKE_DL_LIBS} m)
  endif()
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    # Anonymous version script: export only the public C ABI on Linux and hide
    # symbols pulled in from the static Rust bridge.  LINK_DEPENDS makes the map
    # file part of link dependency tracking.
    set(DVTRIM_EXPORTS_MAP "${CMAKE_CURRENT_SOURCE_DIR}/src/cm29_exports.map")
    target_link_options(dvtrim PRIVATE "LINKER:--version-script=${DVTRIM_EXPORTS_MAP}")
    set_property(TARGET dvtrim APPEND PROPERTY LINK_DEPENDS "${DVTRIM_EXPORTS_MAP}")
  endif()
  if(WIN32)
    target_compile_definitions(dvtrim_cm29_objects PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    # Static Rust std + libdovi on Windows requires the Winsock/BCrypt/NT libs.
    target_link_libraries(dvtrim PRIVATE ws2_32 userenv bcrypt ntdll advapi32 synchronization)
  endif()
  if(MINGW)
    # Make the DLL independent of MinGW runtime DLLs.
    target_link_options(dvtrim PRIVATE -static)
  endif()

  # Place the shared library (and DLL on Windows) in DVTRIM_OUTPUT_DIR.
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
endif()

# --- Native unit tests -------------------------------------------------------
function(dvtrim_add_native_test name)
  add_executable(${name} ${ARGN})
  target_include_directories(${name} PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src"
    "${DVTRIM_GEN_DIR}")
  target_link_libraries(${name} PRIVATE Threads::Threads)
  if(MSVC)
    target_compile_options(${name} PRIVATE
      /std:c++20 /O2 /EHsc /arch:AVX2 /fp:precise /permissive- /W4 /utf-8 /bigobj)
    target_compile_options(${name} PRIVATE /fp:precise)
    target_compile_definitions(${name} PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
  elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
    target_compile_options(${name} PRIVATE
      -O3 -mavx2 -mno-avx512f -fno-fast-math -ffp-contract=off -Wall -Wextra)
    target_compile_options(${name} PRIVATE -fno-fast-math -ffp-contract=off)
  endif()
  if(UNIX AND NOT APPLE)
    target_link_libraries(${name} PRIVATE ${CMAKE_DL_LIBS} m)
  endif()
endfunction()

function(dvtrim_link_rpu_bridge name)
  target_link_libraries(${name} PRIVATE "${DVTRIM_RPU_LIB}")
  if(WIN32)
    target_link_libraries(${name} PRIVATE ws2_32 userenv bcrypt ntdll advapi32 synchronization)
  endif()
  add_dependencies(${name} dvtrim_rpu_bridge)
endfunction()

if(DVTRIM_CORE_TESTS_ONLY OR DVTRIM_BUILD_TESTS)
  enable_testing()
  dvtrim_add_native_test(test_tables tests/native/test_tables.cpp src/cm29_tables.cpp)
  dvtrim_add_native_test(test_cache tests/native/test_cache.cpp src/cm29_tables.cpp src/cm29_cache.cpp)
  dvtrim_add_native_test(test_rpu tests/native/test_rpu.cpp src/cm29_rpu.cpp)
  dvtrim_link_rpu_bridge(test_rpu)
  add_test(NAME test_tables COMMAND test_tables)
  add_test(NAME test_cache COMMAND test_cache)
  add_test(NAME test_rpu COMMAND test_rpu)

  # --- Offline CM 2.9 tests (available in both modes: the offline data comes
  # from the repository cm29_data/ files, never from a kernel-object dump) ---
  set(DVTRIM_TEST_DATA_DIR "${CMAKE_CURRENT_SOURCE_DIR}/tests/native/data")
  dvtrim_add_native_test(test_offline_params tests/native/test_offline_params.cpp
    src/cm_offline_params.cpp)
  target_include_directories(test_offline_params PRIVATE "${DVTRIM_TEST_DATA_DIR}")
  add_test(NAME test_offline_params COMMAND test_offline_params)

  dvtrim_add_native_test(test_offline_core tests/native/test_offline_core.cpp
    src/cm_offline_avx2.cpp src/cm_offline_frame.cpp src/cm_offline_kernels.cpp
    src/cm_offline_lut.cpp src/cm_offline_params.cpp
    $<TARGET_OBJECTS:dvtrim_offline_data>)
  target_include_directories(test_offline_core PRIVATE "${DVTRIM_TEST_DATA_DIR}")
  target_compile_definitions(test_offline_core PRIVATE
    "DVTRIM_TEST_DATA_DIR=\"${DVTRIM_TEST_DATA_DIR}\"")
  if(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
    # Match the production scalar offline objects (hardware FMA).
    target_compile_options(test_offline_core PRIVATE -mfma)
  endif()
  add_test(NAME test_offline_core COMMAND test_offline_core)

  dvtrim_add_native_test(test_offline_meta tests/native/test_offline_meta.cpp
    src/cm_offline_meta.cpp src/cm_offline_rpu.cpp)
  dvtrim_link_rpu_bridge(test_offline_meta)
  add_test(NAME test_offline_meta COMMAND test_offline_meta)

  dvtrim_add_native_test(test_offline_rpu tests/native/test_offline_rpu.cpp
    src/cm_offline_meta.cpp src/cm_offline_rpu.cpp)
  target_include_directories(test_offline_rpu PRIVATE "${DVTRIM_TEST_DATA_DIR}")
  target_compile_definitions(test_offline_rpu PRIVATE
    "DVTRIM_TEST_DATA_DIR=\"${DVTRIM_TEST_DATA_DIR}\"")
  dvtrim_link_rpu_bridge(test_offline_rpu)
  add_test(NAME test_offline_rpu COMMAND test_offline_rpu)

  dvtrim_add_native_test(test_offline_frame tests/native/test_offline_frame.cpp
    src/cm_offline_avx2.cpp src/cm_offline_frame.cpp src/cm_offline_kernels.cpp
    src/cm_offline_lut.cpp src/cm_offline_params.cpp
    $<TARGET_OBJECTS:dvtrim_offline_data>)
  target_include_directories(test_offline_frame PRIVATE "${DVTRIM_TEST_DATA_DIR}")
  target_compile_definitions(test_offline_frame PRIVATE
    "DVTRIM_TEST_DATA_DIR=\"${DVTRIM_TEST_DATA_DIR}\"")
  if(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
    # Match the production scalar offline objects (hardware FMA).
    target_compile_options(test_offline_frame PRIVATE -mfma)
  endif()
  add_test(NAME test_offline_frame COMMAND test_offline_frame)

  # Scalar vs AVX2 differential test (both build modes): kernel A/B, 65^3 LUT
  # sampler, YUV rows, full RGB16/YUV frame pipeline, golden vectors, random
  # and boundary inputs.  DVTRIM_OFFLINE_TEST_HOOKS only enables branch
  # counters in the scalar kernel A so the test can prove that the frac(u)
  # fallback sides and all LUT2 inversion branches were exercised.
  dvtrim_add_native_test(test_offline_avx2 tests/native/test_offline_avx2.cpp
    src/cm_offline_avx2.cpp src/cm_offline_frame.cpp src/cm_offline_kernels.cpp
    src/cm_offline_lut.cpp src/cm_offline_params.cpp
    $<TARGET_OBJECTS:dvtrim_offline_data>)
  target_include_directories(test_offline_avx2 PRIVATE "${DVTRIM_TEST_DATA_DIR}")
  target_compile_definitions(test_offline_avx2 PRIVATE
    "DVTRIM_TEST_DATA_DIR=\"${DVTRIM_TEST_DATA_DIR}\""
    DVTRIM_OFFLINE_TEST_HOOKS)
  if(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
    target_compile_options(test_offline_avx2 PRIVATE -mfma)
  endif()
  add_test(NAME test_offline_avx2 COMMAND test_offline_avx2)

  if(NOT DVTRIM_CORE_TESTS_ONLY)
    dvtrim_add_native_test(test_avx2 tests/native/test_avx2.cpp src/cm29_avx2.cpp
      src/cm29_color.cpp src/cm29_tables.cpp $<TARGET_OBJECTS:dvtrim_fixed>)
    dvtrim_add_native_test(test_frame tests/native/test_frame.cpp src/cm29_frame.cpp
      src/cm29_color.cpp src/cm29_cache.cpp src/cm29_tables.cpp $<TARGET_OBJECTS:dvtrim_fixed>)
    add_test(NAME test_avx2 COMMAND test_avx2)
    add_test(NAME test_frame COMMAND test_frame)

    # E2E helper: render one RGB16 frame through the offline clip's test-only
    # RGB16 -> RGB16 path (used by work/v1_2/p1_b3a/scripts/e2e_rgb16.py).
    add_executable(dvtrim_render_rgb16 tests/native/render_rgb16_cli.cpp)
    target_include_directories(dvtrim_render_rgb16 PRIVATE
      "${CMAKE_CURRENT_SOURCE_DIR}/src"
      "${DVTRIM_GEN_DIR}")
    target_link_libraries(dvtrim_render_rgb16 PRIVATE
      $<TARGET_OBJECTS:dvtrim_offline_objects>
      $<TARGET_OBJECTS:dvtrim_offline_data>
      Threads::Threads)
    dvtrim_link_rpu_bridge(dvtrim_render_rgb16)
    if(MSVC)
      target_compile_options(dvtrim_render_rgb16 PRIVATE
        /std:c++20 /O2 /EHsc /fp:precise /permissive- /W4 /utf-8)
    elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
      target_compile_options(dvtrim_render_rgb16 PRIVATE
        -O2 -fno-fast-math -ffp-contract=off -Wall -Wextra)
    endif()
    if(UNIX AND NOT APPLE)
      target_link_libraries(dvtrim_render_rgb16 PRIVATE ${CMAKE_DL_LIBS} m)
    endif()

    # C ABI test: links the production shared library (needs the DEE fixed
    # tables and the Rust bridge).
    add_executable(test_offline_api tests/native/test_offline_api.cpp)
    target_include_directories(test_offline_api PRIVATE
      "${CMAKE_CURRENT_SOURCE_DIR}/src"
      "${DVTRIM_TEST_DATA_DIR}")
    target_compile_definitions(test_offline_api PRIVATE
      "DVTRIM_TEST_DATA_DIR=\"${DVTRIM_TEST_DATA_DIR}\"")
    target_link_libraries(test_offline_api PRIVATE dvtrim Threads::Threads)
    if(MSVC)
      target_compile_options(test_offline_api PRIVATE
        /std:c++20 /O2 /EHsc /fp:precise /permissive- /W4 /utf-8)
    elseif(CMAKE_CXX_COMPILER_ID MATCHES "^(GNU|Clang|AppleClang)$")
      target_compile_options(test_offline_api PRIVATE
        -O2 -fno-fast-math -ffp-contract=off -Wall -Wextra)
    endif()
    add_test(NAME test_offline_api COMMAND test_offline_api)
    # Windows has no build-tree RPATH: test_offline_api.exe is written to the
    # build tree while dvtrim.dll is written to DVTRIM_OUTPUT_DIR.  Copy the
    # DLL next to the test executable so the Windows loader finds it.  The
    # generator expressions handle multi-config generators, and the command is
    # only registered on Windows (Linux/macOS use the build-tree RPATH).
    if(WIN32)
      add_custom_command(TARGET test_offline_api POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E copy_if_different
                "$<TARGET_FILE:dvtrim>"
                "$<TARGET_FILE_DIR:test_offline_api>"
        COMMENT "Copying dvtrim DLL next to test_offline_api"
        VERBATIM)
    endif()
  endif()
endif()
