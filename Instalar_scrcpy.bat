@echo off
title Instalar scrcpy
echo.
echo  Instalando scrcpy con winget...
echo.

where winget >nul 2>nul
if errorlevel 1 (
    echo  winget no esta disponible en este equipo.
    echo.
    echo  Descarga scrcpy manualmente y copia scrcpy.exe en:
    echo    %~dp0tools\scrcpy\scrcpy.exe
    echo.
    pause
    exit /b 1
)

winget install --id Genymobile.scrcpy -e

echo.
echo  Instalacion finalizada. Reinicia Charmie si estaba abierto.
pause
