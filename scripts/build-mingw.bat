@echo off
rem DVTrim 1.1.0 MinGW-w64 build helper (thin wrapper around CMake).
rem Usage: scripts\build-mingw.bat [build-dir] [output-dir]
rem   build-dir   CMake binary directory (default: build\mingw)
rem   output-dir  directory for dvtrim.dll and DVTrim.py (default: build\runtime)
rem The default output is independent of the build directory: the CMake tree
rem stays in build\mingw while the runtime files go to build\runtime.
rem The local kernel-object dump must be supplied as DVTRIM_KOBJ=<file>.
rem The source root is never used as the default output, so an existing
rem dvtrim.dll there is left untouched.
rem Rust note: CMake runs cargo for the host target.  The Rust staticlib must
rem be built for x86_64-pc-windows-gnu to match MinGW-w64; an
rem x86_64-pc-windows-msvc Rust toolchain produces an MSVC staticlib that
rem MinGW cannot link.  Install the GNU Rust toolchain (for example
rem "rustup default stable-gnu" or "rustup toolchain install stable-x86_64-pc-windows-gnu").
rem Set CARGO_NET_OFFLINE=true to build offline.
setlocal EnableExtensions

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "BUILD=%ROOT%\build\mingw"
set "OUT=%ROOT%\build\runtime"
set "POSITIONAL=0"

:parse
if "%~1"=="" goto parsed
if /I "%~1"=="--help" goto usage
if /I "%~1"=="-h" goto usage
if /I "%~1"=="--build-dir" (
    if "%~2"=="" (
        echo [DVTrim] --build-dir needs a value
        exit /b 2
    )
    set "BUILD=%~2"
    shift
    shift
    goto parse
)
if /I "%~1"=="--output-dir" (
    if "%~2"=="" (
        echo [DVTrim] --output-dir needs a value
        exit /b 2
    )
    set "OUT=%~2"
    shift
    shift
    goto parse
)
if "%POSITIONAL%"=="0" (
    set "BUILD=%~1"
    set "POSITIONAL=1"
    shift
    goto parse
)
if "%POSITIONAL%"=="1" (
    set "OUT=%~1"
    set "POSITIONAL=2"
    shift
    goto parse
)
echo [DVTrim] Too many positional arguments: %~1
exit /b 2

:usage
echo Usage: set DVTRIM_KOBJ=path\to\kobj.bin ^&^& %~nx0 [build-dir] [output-dir]
echo   build-dir   default: build\mingw
echo   output-dir  default: build\runtime (receives dvtrim.dll and DVTrim.py)
exit /b 0

:parsed
if "%DVTRIM_KOBJ%"=="" (
    echo [DVTrim] DVTRIM_KOBJ is not set. Set DVTRIM_KOBJ=path\to\kobj.bin.
    exit /b 1
)
if not exist "%DVTRIM_KOBJ%" (
    echo [DVTrim] DVTRIM_KOBJ does not name an existing file: %DVTRIM_KOBJ%
    exit /b 1
)

where cmake >nul 2>nul
if errorlevel 1 (
    echo [DVTrim] cmake was not found in PATH.
    exit /b 1
)
where g++ >nul 2>nul
if errorlevel 1 (
    echo [DVTrim] g++ was not found in PATH. Install MinGW-w64 and add its bin directory to PATH.
    exit /b 1
)
where cargo >nul 2>nul
if errorlevel 1 (
    echo [DVTrim] cargo was not found in PATH. Install Rust for x86_64-pc-windows-gnu.
    exit /b 1
)
for /f "tokens=2 delims=:" %%T in ('rustc -vV ^| findstr /b "host:"') do set "RUST_HOST=%%T"
set "RUST_HOST=%RUST_HOST: =%"
if /I not "%RUST_HOST%"=="x86_64-pc-windows-gnu" (
    echo [DVTrim] Rust host target is "%RUST_HOST%", but MinGW needs x86_64-pc-windows-gnu.
    echo [DVTrim] Install the GNU Rust toolchain rustup default stable-gnu so the staticlib matches MinGW-w64.
    exit /b 1
)

if not exist "%BUILD%" mkdir "%BUILD%"
if not exist "%OUT%" mkdir "%OUT%"

rem Use Ninja when available, otherwise the MinGW Makefiles generator.
set "GEN_ARGS="
where ninja >nul 2>nul
if errorlevel 1 (
    set "GEN_ARGS=-G "MinGW Makefiles""
) else (
    set "GEN_ARGS=-G Ninja"
)

echo [DVTrim] Configuring in %BUILD% (output: %OUT%)
cmake -S "%ROOT%" -B "%BUILD%" %GEN_ARGS% -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=g++ ^
    -DDVTRIM_KOBJ="%DVTRIM_KOBJ%" -DDVTRIM_OUTPUT_DIR="%OUT%"
if errorlevel 1 exit /b 1

echo [DVTrim] Building dvtrim.dll
cmake --build "%BUILD%" --config Release
if errorlevel 1 exit /b 1

if not exist "%OUT%\dvtrim.dll" (
    echo [DVTrim] Build finished but %OUT%\dvtrim.dll is missing.
    exit /b 1
)
copy /Y "%ROOT%\DVTrim.py" "%OUT%\DVTrim.py" >nul
if errorlevel 1 exit /b 1
echo [DVTrim] Runtime files in %OUT%: dvtrim.dll DVTrim.py
endlocal
