@echo off
setlocal
cd /d "%~dp0"

echo === Installing Python requirements ===
python -m pip install -r requirements.txt
if errorlevel 1 goto :err

echo === Building the app with PyInstaller ===
python -m PyInstaller --noconfirm --clean --onedir --windowed --name Bluff --icon assets\icon.ico --add-data "assets;assets" --collect-all customtkinter --hidden-import pystray._win32 app.py
if errorlevel 1 goto :err

echo === Building the installer with Inno Setup ===
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not exist %ISCC% goto :noinno

%ISCC% installer.iss
if errorlevel 1 goto :err

echo.
echo Done! Your installer is in the installer_output folder.
pause
exit /b 0

:noinno
echo.
echo Inno Setup 6 was not found. Install it from https://jrsoftware.org/isdl.php
echo then run build.bat again. (The app itself was built in dist\Bluff.)
pause
exit /b 1

:err
echo.
echo Build failed - see the messages above.
pause
exit /b 1
