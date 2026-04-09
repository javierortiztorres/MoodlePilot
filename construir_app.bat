@echo off
echo =======================================================
echo   MoodlePilot - Compilador de Aplicacion para Gestores
echo =======================================================
echo.
echo Instalando dependencias necesarias (PyInstaller)...
python -m pip install pyinstaller
echo.
echo Compilando la aplicacion (esto puede tardar varios minutos)...
python -m PyInstaller --noconsole --onefile --add-data "%LOCALAPPDATA%\ms-playwright;playwright/driver/package/.local-browsers" gestor_app.py
if %errorlevel% neq 0 (
    echo.
    echo ERROR: Fallo la compilacion. Revisa los mensajes de arriba.
    pause
    exit /b %errorlevel%
)
echo.
echo Creando archivo ZIP para distribuir...
powershell Compress-Archive -Path dist\gestor_app.exe -DestinationPath MoodlePilot_Gestor.zip -Force
if %errorlevel% neq 0 (
    echo.
    echo ERROR: Fallo la creacion del archivo ZIP.
    pause
    exit /b %errorlevel%
)
echo.
echo =======================================================
echo EXITOSO: Se ha creado el archivo "MoodlePilot_Gestor.zip" en la carpeta de tu proyecto.
echo Ese archivo comprimido es el que le debes pasar a los gestores.
echo =======================================================
pause