@echo off
rem One-click MSVC build for the DVTrim native kernel (C++20, AVX2, /fp:precise).
rem Usage: scripts\build-msvc.bat [build-dir]
rem The DLL is written to the project root as dvtrim.dll next to DVTrim.py;
rem all other build output stays in build-dir (default: build\msvc).
setlocal EnableExtensions

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "BUILD=%ROOT%\build\msvc"

:parse
if "%~1"=="" goto parsed
if /I "%~1"=="--help" goto usage
set "BUILD=%~1"
shift
goto parse

:usage
echo Usage: %~nx0 [build-dir]
exit /b 0

:parsed
where cmake >nul 2>nul
if errorlevel 1 (
    echo [DVTrim] cmake was not found in PATH.
    exit /b 1
)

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

echo [DVTrim] Configuring in %BUILD%
cmake -S "%ROOT%" -B "%BUILD%" %GEN_ARGS% %VS_ARGS% -DCMAKE_BUILD_TYPE=Release
if errorlevel 1 (
    echo [DVTrim] CMake configuration failed. Install Visual Studio Build Tools with the Desktop development with C++ workload.
    exit /b 1
)

echo [DVTrim] Building dvtrim.dll
cmake --build "%BUILD%" --config Release
if errorlevel 1 exit /b 1

if not exist "%ROOT%\dvtrim.dll" (
    echo [DVTrim] Build finished but dvtrim.dll is missing.
    exit /b 1
)
echo [DVTrim] Built %ROOT%\dvtrim.dll
endlocal
