@echo off
setlocal
cd /d "%~dp0"
call tool\setup.bat || goto failed
set "gcc=tool\data\packages\arduino\tools\avr-gcc\7.3.0-atmel3.6.1-arduino7"
if not exist "%gcc%\ready" (
    mkdir "%gcc%" 2>nul
    tar.exe -xf tool\avr-gcc-7.3.0-atmel3.6.1-arduino7-i686-w64-mingw32.zip --strip-components 1 -C "%gcc%" || goto failed
    type nul > "%gcc%\ready"
)
set "libs=tool\data\user\libraries"
if not exist "%libs%\Servo-1.3.0.ready" (
    mkdir "%libs%" 2>nul
    tar.exe -xf tool\Servo-1.3.0.zip -C "%libs%" || goto failed
    type nul > "%libs%\Servo-1.3.0.ready"
)
"%cli%" compile --fqbn arduino:avr:nano:cpu=atmega328 --output-dir build mini_cube_solver_nano || goto failed
copy /y build\mini_cube_solver_nano.ino.hex mini_cube_solver_nano\ >nul || goto failed
echo Firmware updated.
pause
exit /b 0
:failed
echo Build failed.
pause
exit /b 1
