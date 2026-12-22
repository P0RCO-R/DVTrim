cmake_minimum_required(VERSION 3.20)

project(DVTrim VERSION 1.1.0 LANGUAGES CXX)

# DVTrim 1.1.0 production build for GCC, MinGW-w64 and MSVC.
# Native core: CM 2.9 renderer (src/cm29_*.cpp), fixed tables generated into
# the build tree and the libdovi RPU bridge (Rust static library built by
# cargo --locked --release into an external target directory).
# The shared library keeps the 1.0.0 output name (dvtrim / dvtrim.dll) and
# the DVTRIM_OUTPUT_DIR destination semantics.
#
# Build modes:
#   default: production shared library using the bundled cm29_data/ fixed
#       tables (DVTRIM_KOBJ is optional and overrides them with a local dump).
#   -DDVTRIM_BUILD_TESTS=ON: production library plus the full native CTest
#       suite (test_tables, test_cache, test_rpu, test_avx2, test_frame).
#   -DDVTRIM_CORE_TESTS_ONLY=ON: data-free core mode.  No production library
#       is generated, DVTRIM_KOBJ is not needed and no fixed tables are
#       generated (no placeholder data is substituted for the real tables).
#       All cm29 production translation units (including the AVX2 kernel) are
#       compiled into an object library, the Rust bridge is built and linked
#       into test_rpu, and CTest registers only test_tables, test_cache and
#       test_rpu.  This option takes precedence over DVTRIM_BUILD_TESTS.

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
if(NOT DVTRIM_CORE_TESTS_ONLY)
  set(DVTRIM_KOBJ "" CACHE FILEPATH
      "Optional local kernel-object dump overriding the bundled fixed tables")
  if(NOT DVTRIM_KOBJ AND DEFINED ENV{DVTRIM_KOBJ} AND NOT "$ENV{DVTRIM_KOBJ}" STREQUAL "")
    # Persist the environment value so later reconfigures keep using it.
    set(DVTRIM_KOBJ "$ENV{DVTRIM_KOBJ}" CACHE FILEPATH
        "Optional local kernel-object dump overriding the bundled fixed tables" FORCE)
  endif()
  set(DVTRIM_DATA_DIR "${CMAKE_CURRENT_SOURCE_DIR}/cm29_data" CACHE PATH
      "Directory with the four bundled fixed table files")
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

# --- Production shared library -----------------------------------------------
if(NOT DVTRIM_CORE_TESTS_ONLY)
  add_library(dvtrim_fixed OBJECT "${DVTRIM_GEN_SOURCE}")
  target_include_directories(dvtrim_fixed PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
  add_library(dvtrim SHARED
    $<TARGET_OBJECTS:dvtrim_cm29_objects>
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
  if(NOT DVTRIM_CORE_TESTS_ONLY)
    dvtrim_add_native_test(test_avx2 tests/native/test_avx2.cpp src/cm29_avx2.cpp
      src/cm29_color.cpp src/cm29_tables.cpp $<TARGET_OBJECTS:dvtrim_fixed>)
    dvtrim_add_native_test(test_frame tests/native/test_frame.cpp src/cm29_frame.cpp
      src/cm29_color.cpp src/cm29_cache.cpp src/cm29_tables.cpp $<TARGET_OBJECTS:dvtrim_fixed>)
    add_test(NAME test_avx2 COMMAND test_avx2)
    add_test(NAME test_frame COMMAND test_frame)
  endif()
endif()
