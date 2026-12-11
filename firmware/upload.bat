@echo off
setlocal
cd /d "%~dp0"
call tool\setup.bat || goto failed
"%cli%" board list || goto failed
set "port="
set /p "port=Nano port (e.g. COM5, Enter to cancel): "
if not defined port exit /b 0
set "port=%port: =%"
if not defined port exit /b 0
"%cli%" upload -p "%port%" --fqbn arduino:avr:nano:cpu=atmega328 --input-file mini_cube_solver_nano\mini_cube_solver_nano.ino.hex || goto failed
echo Upload complete.
pause
exit /b 0
:failed
echo Upload failed.
pause
exit /b 1
