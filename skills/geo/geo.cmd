@echo off
rem Geo Engine launcher for cmd / PowerShell:  geo.cmd ^<script^> [args]  ^|  geo.cmd case ^<name^>
rem This file only finds uv and Python 3.12; the rest is in tools\launch.py.
chcp 65001 >nul
setlocal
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
set "GEO_PY="
for /f "delims=" %%i in ('"%GEO_REAL_UV%" python find %UV_PYTHON% 2^>nul') do set "GEO_PY=%%i"
if not defined GEO_PY (
  "%GEO_REAL_UV%" python install %UV_PYTHON% 1>&2
  for /f "delims=" %%i in ('"%GEO_REAL_UV%" python find %UV_PYTHON%') do set "GEO_PY=%%i"
)
"%GEO_PY%" "%~dp0tools\launch.py" %*
exit /b %ERRORLEVEL%
