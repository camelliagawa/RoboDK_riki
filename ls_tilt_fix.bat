@echo off
rem ============================================================
rem  Fix the wheel-width tilt of every stroke in HaR.LS / HaL.LS
rem  (stops the knife riding one corner of the wheel).
rem
rem  Drag and drop HaR.LS and HaL.LS onto this file.
rem  The fixed files are written to a "tilt_fixed" folder next to
rem  the input files (same names). The originals are not changed.
rem  Transfer tilt_fixed\HaR.LS and tilt_fixed\HaL.LS to the robot.
rem
rem  This launcher auto-updates to the latest version (git pull).
rem  NOTE: keep this file ASCII-only.
rem ============================================================
cd /d "%~dp0"
set GIT_TERMINAL_PROMPT=0
echo Updating to latest (git pull)...
git pull
python ls_tilt_fix.py %*
pause
