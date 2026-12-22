@echo off
rem DVTrim 1.1.0 MSVC build helper (thin wrapper around CMake).
rem Usage: scripts\build-msvc.bat [build-dir] [output-dir]
rem   build-dir   CMake binary directory (default: build\msvc)
rem   output-dir  directory for dvtrim.dll and DVTrim.py (default: build\runtime)
rem The default output is independent of the build directory: the CMake tree
rem stays in build\msvc while the runtime files go to build\runtime.
rem The local kernel-object dump must be supplied as DVTRIM_KOBJ=<file>.
rem The source root is never used as the default output, so an existing
rem dvtrim.dll there is left untouched.
rem Rust note: CMake runs cargo for the host target.  The Rust staticlib must
rem be built for x86_64-pc-windows-msvc to match MSVC; an x86_64-pc-windows-gnu
rem (MinGW) Rust toolchain cannot be linked here.  Set CARGO_NET_OFFLINE=true
rem to build offline.
setlocal EnableExtensions

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "BUILD=%ROOT%\build\msvc"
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
echo   build-dir   default: build\msvc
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
where cargo >nul 2>nul
if errorlevel 1 (
    echo [DVTrim] cargo was not found in PATH. Install Rust for x86_64-pc-windows-msvc.
    exit /b 1
)
for /f "tokens=2 delims=:" %%T in ('rustc -vV ^| findstr /b "host:"') do set "RUST_HOST=%%T"
set "RUST_HOST=%RUST_HOST: =%"
if /I not "%RUST_HOST%"=="x86_64-pc-windows-msvc" (
    echo [DVTrim] Rust host target is "%RUST_HOST%", but MSVC needs x86_64-pc-windows-msvc.
    echo [DVTrim] Use an MSVC Rust toolchain rustup default stable-msvc so the staticlib matches MSVC.
    exit /b 1
)

if not exist "%BUILD%" mkdir "%BUILD%"
if not exist "%OUT%" mkdir "%OUT%"

rem Inside a Developer Command Prompt use Ninja or NMake with cl.exe.
rem Otherwise let CMake locate the installed Visual Studio generator.
set "GEN_ARGS="
set "VS_ARGS="
where cl >nul 2>nul
if errorlevel 1 (
    echo [DVTrim] cl.exe is not in PATH; using the default Visual Studio generator.
    set "VS_ARGS=-A x64"
) else (
    where ninja >nul 2>nul
    if errorlevel 1 (
        set "GEN_ARGS=-G "NMake Makefiles""
    ) else (
        set "GEN_ARGS=-G Ninja"
    )
)

echo [DVTrim] Configuring in %BUILD% (output: %OUT%)
cmake -S "%ROOT%" -B "%BUILD%" %GEN_ARGS% %VS_ARGS% -DCMAKE_BUILD_TYPE=Release ^
    -DDVTRIM_KOBJ="%DVTRIM_KOBJ%" -DDVTRIM_OUTPUT_DIR="%OUT%"
if errorlevel 1 (
    echo [DVTrim] CMake configuration failed. Install Visual Studio Build Tools with the Desktop development with C++ workload.
    exit /b 1
)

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
