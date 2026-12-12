@echo off
REM Build the PYNQ-Z2 overlay (Vivado 2022.1 - 2024.2; verified with 2024.1).
REM Uses vivado from PATH, else the newest installation under C:\Xilinx\Vivado.
setlocal
set "VIV=vivado"
where vivado >nul 2>nul
if errorlevel 1 (
  set "VIV="
  for /f "delims=" %%d in ('dir /b /ad /o-n "C:\Xilinx\Vivado" 2^>nul') do if not defined VIV if exist "C:\Xilinx\Vivado\%%d\bin\vivado.bat" set "VIV=C:\Xilinx\Vivado\%%d\bin\vivado.bat"
)
if not defined VIV (
  echo ERROR: Vivado not found on PATH or under C:\Xilinx\Vivado.
  exit /b 1
)
cd /d "%~dp0"
call "%VIV%" -mode batch -source build.tcl -log build_vivado.log -journal build_vivado.jou -tclargs %*
