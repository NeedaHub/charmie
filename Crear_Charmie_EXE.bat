@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Crear Charmie EXE

echo.
echo  Creando EXE portable de Charmie...
echo.

set "APPDIR=%~dp0"
set "PYEXE="

if exist "%APPDIR%LogViewerPDA_portable.zip" del /F /Q "%APPDIR%LogViewerPDA_portable.zip" >nul 2>nul
if exist "%APPDIR%Charmie_portable.zip" del /F /Q "%APPDIR%Charmie_portable.zip" >nul 2>nul
if exist "%APPDIR%dist\LogViewerPDA" rmdir /S /Q "%APPDIR%dist\LogViewerPDA" >nul 2>nul
if exist "%APPDIR%build\LogViewerPDA" rmdir /S /Q "%APPDIR%build\LogViewerPDA" >nul 2>nul
if exist "%APPDIR%dist\Charmie" rmdir /S /Q "%APPDIR%dist\Charmie" >nul 2>nul
if exist "%APPDIR%build\Charmie" rmdir /S /Q "%APPDIR%build\Charmie" >nul 2>nul

if exist "%APPDIR%runtime\python.exe" set "PYEXE=%APPDIR%runtime\python.exe"

if not defined PYEXE (
    for /f "delims=" %%i in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do (
        if exist "%%i" set "PYEXE=%%i"
    )
)

if not defined PYEXE (
    for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if exist "%%d\python.exe" set "PYEXE=%%d\python.exe"
    )
)

if not defined PYEXE (
    echo  Python no encontrado. Ejecuta primero Iniciar_Charmie.bat para instalarlo.
    pause
    exit /b 1
)

echo  Usando Python:
echo    "%PYEXE%"
echo.

"%PYEXE%" -m pip install --user --upgrade pip
"%PYEXE%" -m pip install --user PySide6 pyinstaller

echo.
echo  Empaquetando...
echo.

pushd "%APPDIR%"
"%PYEXE%" -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --windowed ^
  --name "Charmie" ^
  --icon "assets\Charmie_Assets\app_icon\charmie_app_icon.ico" ^
  --exclude-module tkinter ^
  --exclude-module _tkinter ^
  --exclude-module tkinter.ttk ^
  --exclude-module tkinter.font ^
  --exclude-module tkinter.filedialog ^
  --exclude-module tkinter.messagebox ^
  --exclude-module tkinterdnd2 ^
  --add-data "profiles;profiles" ^
  --add-data "assets\Charmie_Assets;assets\Charmie_Assets" ^
  log_viewer_qt.py
popd

if errorlevel 1 (
    echo.
    echo  No se pudo crear el EXE.
    pause
    exit /b 1
)

echo.
echo  Copiando scrcpy si esta disponible...
echo.

set "DISTDIR=%APPDIR%dist\Charmie"
set "SCRCPY_TARGET=%DISTDIR%\tools\scrcpy"

if exist "%APPDIR%tools\scrcpy\scrcpy.exe" (
    mkdir "%SCRCPY_TARGET%" >nul 2>nul
    xcopy "%APPDIR%tools\scrcpy\*" "%SCRCPY_TARGET%\" /E /I /Y >nul
) else if exist "%APPDIR%scrcpy\scrcpy.exe" (
    mkdir "%SCRCPY_TARGET%" >nul 2>nul
    xcopy "%APPDIR%scrcpy\*" "%SCRCPY_TARGET%\" /E /I /Y >nul
) else if exist "%USERPROFILE%\Downloads\scrcpy-win64-v3.3.4\scrcpy-win64-v3.3.4\scrcpy.exe" (
    mkdir "%SCRCPY_TARGET%" >nul 2>nul
    xcopy "%USERPROFILE%\Downloads\scrcpy-win64-v3.3.4\scrcpy-win64-v3.3.4\*" "%SCRCPY_TARGET%\" /E /I /Y >nul
)

if exist "%APPDIR%Instalar_scrcpy.bat" (
    copy /Y "%APPDIR%Instalar_scrcpy.bat" "%DISTDIR%\" >nul
)

del /F /Q "%SCRCPY_TARGET%\*.bat" >nul 2>nul

echo.
echo  Creando ZIP portable...
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$zip = Join-Path '%APPDIR%' 'Charmie_portable.zip';" ^
  "if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force };" ^
  "Compress-Archive -Path (Join-Path '%DISTDIR%' '*') -DestinationPath $zip -Force"

echo.
echo  EXE creado en:
echo    %APPDIR%dist\Charmie\Charmie.exe
echo.
echo  ZIP portable creado en:
echo    %APPDIR%Charmie_portable.zip
echo.
pause
