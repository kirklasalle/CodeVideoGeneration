@echo off
setlocal EnableExtensions EnableDelayedExpansion
title CodeVideoGeneration v0.8.5 Launcher
cd /d "%~dp0"

set "PREFLIGHT_ONLY=0"
if /I "%~1"=="--preflight" set "PREFLIGHT_ONLY=1"

set "RUST_BIN=lab\rust_engine\target\release\pure_code_video_rs.exe"
set "FFMPEG_FALLBACK=G:\Program Files\FFmpeg\bin"
set "STUDIO_PORT=8765"

call :PREFLIGHT
if "!PREFLIGHT_ONLY!"=="1" (
    if "!PREFLIGHT_FATAL!"=="1" exit /b 1
    exit /b 0
)

if "!PREFLIGHT_FATAL!"=="1" (
    echo.
    echo [FATAL] Required runtime missing. Fix the error above and retry.
    pause
    exit /b 1
)

:MENU
echo.
echo ============================================================
echo   CodeVideoGeneration v0.8.5 - Launcher Menu
echo ============================================================
echo   [1] Start CodeVideo Studio (Tri-Profile Web UI, :8765)
echo   [2] Start Studio (Custom Port / --allow-dir / No Browser)
echo   [3] Compile Artifacts via CLI (artifact_to_video.py)
echo   [4] Run Full Verification Suite (Rust + API + VLM Tests)
echo   [5] Build / Rebuild Native Rust HD Engine (release)
echo   [6] Open Output Folder (lab\output)
echo   [7] Re-run Preflight Checks
echo   [8] View Recent Trace Log (lab\output\_logs\cvg_trace.log)
echo   [0] Exit
echo ============================================================
if not "!PORT_PID!"=="" (
    echo   Note: Port 8765 is currently LISTENING ^(PID !PORT_PID!^).
)
set "CHOICE="
set /p "CHOICE=Select option [1]: "
if defined CHOICE set "CHOICE=!CHOICE: =!"
if "!CHOICE!"=="" set "CHOICE=1"

if "!CHOICE!"=="1" goto OPT_STUDIO_DEFAULT
if "!CHOICE!"=="2" goto OPT_STUDIO_CUSTOM
if "!CHOICE!"=="3" goto OPT_CLI_COMPILE
if "!CHOICE!"=="4" goto OPT_TEST_SUITE
if "!CHOICE!"=="5" goto OPT_BUILD_RUST
if "!CHOICE!"=="6" goto OPT_OPEN_OUTPUT
if "!CHOICE!"=="7" (
    call :PREFLIGHT
    goto MENU
)
if "!CHOICE!"=="8" goto OPT_VIEW_TRACE
if "!CHOICE!"=="0" (
    echo Exiting CodeVideoGeneration Launcher.
    exit /b 0
)

echo [WARN] Invalid selection: !CHOICE!
goto MENU

:PREFLIGHT
set "PREFLIGHT_FATAL=0"
set "PREFLIGHT_WARNS=0"
set "PORT_PID="

echo.
echo ============================================================
echo   CodeVideoGeneration v0.8.5 - Preflight Checks
echo ============================================================

:: [1/8] Python 3 Runtime
set "PY_VER="
for /f "delims=" %%V in ('python --version 2^>^&1') do set "PY_VER=%%V"
if "!PY_VER!"=="" (
    echo [1/8] [FAIL] Python 3 not found on PATH.
    set "PREFLIGHT_FATAL=1"
) else (
    echo !PY_VER! | findstr /I "Python 3." >nul
    if errorlevel 1 (
        echo [1/8] [FAIL] Unexpected Python output: !PY_VER!
        set "PREFLIGHT_FATAL=1"
    ) else (
        echo [1/8] [OK]   !PY_VER!
    )
)

:: [2/8] Pillow (PIL) for Local 2.5D Animation & Keyframes
if "!PREFLIGHT_FATAL!"=="0" (
    python -c "import PIL" >nul 2>&1
    if errorlevel 1 (
        echo [2/8] [WARN] Pillow ^(PIL^) not installed - Local 2.5D mode unavailable.
        set /a PREFLIGHT_WARNS+=1
    ) else (
        set "PIL_VER="
        for /f "delims=" %%P in ('python -c "import PIL; print(PIL.__version__)" 2^>nul') do set "PIL_VER=%%P"
        echo [2/8] [OK]   Pillow !PIL_VER! ^(Local 2.5D Animation ready^)
    )
) else (
    echo [2/8] [SKIP] Pillow check skipped ^(Python missing^).
)

:: [3/8] FFmpeg & ffprobe
where ffmpeg >nul 2>&1
if errorlevel 1 (
    if exist "!FFMPEG_FALLBACK!\ffmpeg.exe" (
        set "PATH=!FFMPEG_FALLBACK!;!PATH!"
        echo [3/8] [OK]   FFmpeg loaded from !FFMPEG_FALLBACK! ^(session PATH^)
    ) else (
        echo [3/8] [WARN] FFmpeg not found - MP4/MKV and Local 2.5D encode unavailable.
        set /a PREFLIGHT_WARNS+=1
    )
) else (
    set "FF_LINE="
    for /f "tokens=1-3" %%A in ('ffmpeg -version 2^>nul') do (
        if "!FF_LINE!"=="" set "FF_LINE=%%A %%B %%C"
    )
    echo [3/8] [OK]   !FF_LINE!
)

:: [4/8] Native Rust HD Engine
set "CARGO_OK=0"
where cargo >nul 2>&1
if not errorlevel 1 set "CARGO_OK=1"
if exist "!RUST_BIN!" (
    echo [4/8] [OK]   Rust HD binary found ^(!RUST_BIN!^)
) else if "!CARGO_OK!"=="1" (
    echo [4/8] [WARN] Rust HD binary missing - use menu [5] to build release.
    set /a PREFLIGHT_WARNS+=1
) else (
    echo [4/8] [WARN] Rust HD binary missing and cargo not on PATH.
    set /a PREFLIGHT_WARNS+=1
)

:: [5/8] GPU Telemetry (nvidia-smi)
where nvidia-smi >nul 2>&1
if errorlevel 1 (
    echo [5/8] [INFO] nvidia-smi not found - running in CPU mode.
) else (
    set "GPU_INFO="
    for /f "delims=" %%G in ('nvidia-smi --query-gpu^=name^,memory.total --format^=csv^,noheader 2^>nul') do (
        if "!GPU_INFO!"=="" set "GPU_INFO=%%G"
    )
    if "!GPU_INFO!"=="" (
        echo [5/8] [INFO] GPU query returned empty - running in CPU mode.
    ) else (
        echo [5/8] [OK]   GPU: !GPU_INFO!
    )
)

:: [6/8] Local Voice Engine (Windows SAPI TTS)
if "!PREFLIGHT_FATAL!"=="0" (
    set "VOICE_INFO="
    for /f "delims=" %%T in ('python -c "import sys; sys.path.insert(0, 'lab'); from engine.voice_engine import probe_local_voice_capabilities; c=probe_local_voice_capabilities(); print(c['engine'] + '|' + str(len(c['voices'])) + '|' + str(c['available']))" 2^>nul') do set "VOICE_INFO=%%T"
    if "!VOICE_INFO!"=="" (
        echo [6/8] [INFO] Voice probe unavailable - fallback cadence ready.
    ) else (
        for /f "tokens=1-3 delims=|" %%A in ("!VOICE_INFO!") do (
            if "%%C"=="True" (
                echo [6/8] [OK]   Local Voice: %%A ^(%%B voice^(s^) installed^)
            ) else (
                echo [6/8] [INFO] Local Voice: %%A ^(fallback cadence active^)
            )
        )
    )
) else (
    echo [6/8] [SKIP] Voice check skipped ^(Python missing^).
)

:: [7/8] Optional Local Vision LLM Servers (Ollama :11434 / llama.cpp :8080)
if "!PREFLIGHT_FATAL!"=="0" (
    set "VLM_INFO="
    for /f "delims=" %%L in ('python -c "import sys; sys.path.insert(0, 'lab'); from engine.vision_llm import probe_backends; p=probe_backends(); ol='online ('+str(len(p['ollama']['models']))+')' if p['ollama']['online'] else 'offline'; lc='online' if p['llamacpp']['online'] else 'offline'; print('Ollama='+ol+' | llama.cpp='+lc)" 2^>nul') do set "VLM_INFO=%%L"
    if "!VLM_INFO!"=="" (
        echo [7/8] [INFO] VLM servers: probe skipped
    ) else (
        echo [7/8] [INFO] Optional VLMs: !VLM_INFO!
    )
) else (
    echo [7/8] [SKIP] VLM check skipped ^(Python missing^).
)

:: [8/8] Studio Port 8765 Status (LISTENING only, ignore TIME_WAIT)
for /f "tokens=5" %%I in ('netstat -ano -p TCP 2^>nul ^| findstr /R /C:":%STUDIO_PORT% .*LISTENING"') do (
    if "!PORT_PID!"=="" set "PORT_PID=%%I"
)
if "!PORT_PID!"=="" (
    echo [8/8] [OK]   Port !STUDIO_PORT! is free and ready.
) else (
    echo [8/8] [WARN] Port !STUDIO_PORT! is already LISTENING ^(PID !PORT_PID!^).
    set /a PREFLIGHT_WARNS+=1
)

echo ------------------------------------------------------------
if "!PREFLIGHT_FATAL!"=="1" (
    echo   PREFLIGHT FAILED - fix fatal errors above.
) else if !PREFLIGHT_WARNS! GTR 0 (
    echo   PREFLIGHT PASSED WITH !PREFLIGHT_WARNS! WARNING^(S^)
) else (
    echo   PREFLIGHT PASSED - ALL SYSTEMS READY
)
echo ------------------------------------------------------------
exit /b 0

:OPT_STUDIO_DEFAULT
echo.
if not "!PORT_PID!"=="" (
    echo [WARN] Port !STUDIO_PORT! is currently in use by PID !PORT_PID!.
    set "KILL_OLD="
    set /p "KILL_OLD=Stop existing Python server on port !STUDIO_PORT! before starting? (Y/N) [N]: "
    if /I "!KILL_OLD!"=="Y" (
        set "IS_PY=0"
        for /f "tokens=1" %%N in ('tasklist /FI "PID eq !PORT_PID!" /NH 2^>nul') do (
            if /I "%%N"=="python.exe" set "IS_PY=1"
            if /I "%%N"=="pythonw.exe" set "IS_PY=1"
        )
        if "!IS_PY!"=="1" (
            taskkill /PID !PORT_PID! /F >nul 2>&1
            timeout /t 1 /nobreak >nul
            set "PORT_PID="
            echo [OK] Stopped previous Studio process.
        ) else (
            echo [WARN] PID !PORT_PID! is not python.exe. Aborting kill for safety.
            echo Use menu [2] to pick a different port.
            pause
            goto MENU
        )
    ) else (
        echo Launch cancelled. Use menu [2] to start on another port.
        pause
        goto MENU
    )
)
echo Starting CodeVideo Studio v0.8.5 at http://127.0.0.1:!STUDIO_PORT! ...
echo Press Ctrl+C in this window to stop the server and return to menu.
echo.
python lab\studio_server.py --port !STUDIO_PORT!
echo.
pause
call :PREFLIGHT
goto MENU

:OPT_STUDIO_CUSTOM
echo.
set "CUST_PORT="
set /p "CUST_PORT=Port [8765]: "
if "!CUST_PORT!"=="" set "CUST_PORT=8765"

set "ALLOW_DIR="
set /p "ALLOW_DIR=Extra --allow-dir folder (blank for none): "

set "OPEN_BR="
set /p "OPEN_BR=Auto-open browser? (Y/N) [N]: "
if "!OPEN_BR!"=="" set "OPEN_BR=N"

set "STUDIO_ARGS=--port !CUST_PORT!"
if /I not "!OPEN_BR!"=="Y" set "STUDIO_ARGS=!STUDIO_ARGS! --no-open"

echo.
echo Starting CodeVideo Studio at http://127.0.0.1:!CUST_PORT! ...
if "!ALLOW_DIR!"=="" (
    python lab\studio_server.py !STUDIO_ARGS!
) else (
    python lab\studio_server.py !STUDIO_ARGS! --allow-dir "!ALLOW_DIR!"
)
echo.
pause
call :PREFLIGHT
goto MENU

:OPT_CLI_COMPILE
echo.
set "CLI_IN="
set /p "CLI_IN=Input file or folder [PRD.md]: "
if "!CLI_IN!"=="" set "CLI_IN=PRD.md"

set "CLI_OUT="
set /p "CLI_OUT=Output path [lab\output\cli_film.mp4]: "
if "!CLI_OUT!"=="" set "CLI_OUT=lab\output\cli_film.mp4"

echo.
echo Running: python lab\artifact_to_video.py "!CLI_IN!" --output "!CLI_OUT!" --check-determinism
python lab\artifact_to_video.py "!CLI_IN!" --output "!CLI_OUT!" --check-determinism
echo.
pause
goto MENU

:OPT_TEST_SUITE
echo.
echo Running Rust unit tests...
cargo test --manifest-path lab\rust_engine\Cargo.toml
if errorlevel 1 echo [FAIL] Rust unit tests failed.

echo.
echo Running Studio API and E2E Local 2.5D regression tests...
python lab\test_studio_api.py
if errorlevel 1 echo [FAIL] Studio API tests failed.

echo.
echo Running VLM protocol self-test...
python lab\vlm_benchmark_and_critic.py --self-test-protocol
if errorlevel 1 echo [FAIL] VLM protocol self-test failed.

echo.
pause
goto MENU

:OPT_BUILD_RUST
echo.
echo Building native Rust HD engine ^(release profile^)...
cargo build --release --manifest-path lab\rust_engine\Cargo.toml
if errorlevel 1 (
    echo [FAIL] Rust release build failed.
) else (
    echo [OK] Build complete: !RUST_BIN!
)
echo.
pause
call :PREFLIGHT
goto MENU

:OPT_OPEN_OUTPUT
if not exist "lab\output" mkdir "lab\output"
explorer "lab\output"
goto MENU

:OPT_VIEW_TRACE
echo.
if exist "lab\output\_logs\cvg_trace.log" (
    echo --- Last 40 lines of lab\output\_logs\cvg_trace.log ---
    powershell -NoProfile -Command "Get-Content -Path 'lab\output\_logs\cvg_trace.log' -Tail 40"
) else (
    echo [INFO] No trace log found yet at lab\output\_logs\cvg_trace.log
)
echo.
pause
goto MENU
