@echo off
set "cli=tool\arduino-cli.exe"
set "ARDUINO_DIRECTORIES_DATA=%CD%\tool\data"
set "ARDUINO_DIRECTORIES_USER=%CD%\tool\data\user"
if not exist "tool\data\ready-1.8.8" (
    mkdir "tool\data" 2>nul
    tar.exe -xf tool\avr.zip -C tool\data || exit /b 1
    type nul > "tool\data\ready-1.8.8"
)
exit /b 0
