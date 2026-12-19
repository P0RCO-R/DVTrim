@echo off
rem One-click MinGW-w64 build for the DVTrim native kernel (C++20, AVX2, strict FP).
rem Usage: scripts\build-mingw.bat [build-dir]
rem The DLL is written to the project root as dvtrim.dll next to DVTrim.py;
rem all other build output stays in build-dir (default: build\mingw).
setlocal EnableExtensions

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "BUILD=%ROOT%\build\mingw"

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
where g++ >nul 2>nul
if errorlevel 1 (
    echo [DVTrim] g++ was not found in PATH. Install MinGW-w64 and add its bin directory to PATH.
    exit /b 1
)

rem Use Ninja when available, otherwise the MinGW Makefiles generator.
set "GEN_ARGS="
where ninja >nul 2>nul
if errorlevel 1 (
    set "GEN_ARGS=-G "MinGW Makefiles""
) else (
    set "GEN_ARGS=-G Ninja"
)

echo [DVTrim] Configuring in %BUILD%
cmake -S "%ROOT%" -B "%BUILD%" %GEN_ARGS% -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=g++
if errorlevel 1 exit /b 1

echo [DVTrim] Building dvtrim.dll
cmake --build "%BUILD%" --config Release
if errorlevel 1 exit /b 1

if not exist "%ROOT%\dvtrim.dll" (
    echo [DVTrim] Build finished but dvtrim.dll is missing.
    exit /b 1
)
echo [DVTrim] Built %ROOT%\dvtrim.dll
endlocal
