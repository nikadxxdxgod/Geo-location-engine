@echo off
rem Geo Engine launcher for cmd / PowerShell.
rem   geo <script> [args]   run vendor\geo-sleuth\scripts\<script>.py, or tools\<script>.py
rem Goes through tools\uvshim.py (uv's Windows trampoline turns non-ASCII args into "?").
chcp 65001 >nul
setlocal
set "ENGINE=%~dp0"
set "CLAUDE_SKILL_DIR=%ENGINE%vendor\geo-sleuth"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if not defined UV_PYTHON set "UV_PYTHON=3.12"
set "GEO_REAL_UV="
for /f "delims=" %%i in ('where uv 2^>nul') do if not defined GEO_REAL_UV set "GEO_REAL_UV=%%i"
if not defined GEO_REAL_UV if exist "%LOCALAPPDATA%\Programs\uv\uv.exe" set "GEO_REAL_UV=%LOCALAPPDATA%\Programs\uv\uv.exe"
if not defined GEO_REAL_UV (
  echo uv not found: https://docs.astral.sh/uv/getting-started/installation/
  exit /b 1
)
if "%~1"=="" (
  echo usage: geo ^<script^> [args]
  exit /b 0
)
set "GEO_PY="
for /f "delims=" %%i in ('"%GEO_REAL_UV%" python find %UV_PYTHON% 2^>nul') do set "GEO_PY=%%i"
if not defined GEO_PY (
  "%GEO_REAL_UV%" python install %UV_PYTHON%
  for /f "delims=" %%i in ('"%GEO_REAL_UV%" python find %UV_PYTHON%') do set "GEO_PY=%%i"
)
set "GEO_SHIM_CMD=%ENGINE%tools\uv-shim.cmd"
set "UV=%GEO_SHIM_CMD%"
set "SCRIPT=%~n1"
shift
if exist "%CLAUDE_SKILL_DIR%\scripts\%SCRIPT%.py" (
  "%GEO_PY%" "%ENGINE%tools\uvshim.py" run "%CLAUDE_SKILL_DIR%\scripts\%SCRIPT%.py" %1 %2 %3 %4 %5 %6 %7 %8 %9
) else if exist "%ENGINE%tools\%SCRIPT%.py" (
  "%GEO_PY%" "%ENGINE%tools\uvshim.py" run "%ENGINE%tools\%SCRIPT%.py" %1 %2 %3 %4 %5 %6 %7 %8 %9
) else (
  echo unknown script: %SCRIPT%
  exit /b 2
)
