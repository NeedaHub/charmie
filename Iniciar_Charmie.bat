@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Charmie

echo.
echo  Charmie - Iniciando...
echo.

set "APPDIR=%~dp0"
set "PYEXE="

rem 1) Python portable junto a la app, si existe.
if exist "%APPDIR%runtime\python.exe" (
    set "PYEXE=%APPDIR%runtime\python.exe"
)

rem 2) Python Launcher oficial.
if not defined PYEXE (
    for /f "delims=" %%i in ('py -3 -c "import sys, os; print(sys.executable)" 2^>nul') do (
        if exist "%%i" set "PYEXE=%%i"
    )
)

rem 3) Instalaciones por usuario, cualquier version.
if not defined PYEXE (
    for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if exist "%%d\python.exe" set "PYEXE=%%d\python.exe"
    )
)

rem 4) Python real en PATH. Evita fallar si es el alias de Microsoft Store.
if not defined PYEXE (
    for /f "delims=" %%i in ('python -c "import sys, os; print(sys.executable)" 2^>nul') do (
        if exist "%%i" set "PYEXE=%%i"
    )
)

rem 5) Si no hay Python, instalar sin admin con winget.
if not defined PYEXE (
    echo  Python no encontrado. Intentando instalar Python para este usuario...
    echo.
    where winget >nul 2>nul
    if errorlevel 1 (
        echo  No se encontro Python ni winget.
        echo.
        echo  Soluciones:
        echo    1. Instalar Python 3 desde https://www.python.org/downloads/
        echo    2. O generar una version EXE desde tu equipo con Crear_Charmie_EXE.bat
        echo.
        pause
        exit /b 1
    )

    winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements
    echo.

    for /f "delims=" %%i in ('py -3 -c "import sys, os; print(sys.executable)" 2^>nul') do (
        if exist "%%i" set "PYEXE=%%i"
    )
    if not defined PYEXE (
        for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
            if exist "%%d\python.exe" set "PYEXE=%%d\python.exe"
        )
    )
)

if not defined PYEXE (
    echo  No se pudo localizar Python despues de la instalacion.
    pause
    exit /b 1
)

echo  Usando Python:
echo    "%PYEXE%"
echo.

"%PYEXE%" -m pip --version >nul 2>nul
if errorlevel 1 (
    echo  Activando pip...
    "%PYEXE%" -m ensurepip --upgrade
    echo.
)

"%PYEXE%" -c "import PySide6" >nul 2>nul
if errorlevel 1 (
    echo  Instalando interfaz Qt/PySide6...
    "%PYEXE%" -m pip install --user --upgrade pip
    "%PYEXE%" -m pip install --user PySide6
    echo.
)

"%PYEXE%" "%APPDIR%log_viewer_qt.py"

if errorlevel 1 (
    echo.
    echo  La app cerro con un error.
    pause
)
