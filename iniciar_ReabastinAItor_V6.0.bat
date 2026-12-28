@echo off
setlocal EnableExtensions
pushd "%~dp0" || exit /b 1
title CEROSA - Compras
set "PYTHONUTF8=1"
set "MPLBACKEND=Agg"
set "APP=streamlit_app\reabastecimiento.py"
set "PYTHON_CEROSA=.venv-cerosa\Scripts\python.exe"
set "PYTHON_LOCAL=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
set "VERIFICAR_PYTHON=import struct, sys; assert sys.version_info[:2] == (3, 11) and struct.calcsize('P') == 8"
set "REQUISITOS=streamlit_app\requirements.txt"
set "REQUISITOS_INSTALADOS=.venv-cerosa\.requirements-instalados.txt"
set "REPORTE=forecast_app\data\output\06_dashboard_compras\reporte_compras_final.xlsx"

if not exist "%APP%" (
    echo Coloca este archivo junto a la carpeta streamlit_app, en la raiz de cerosa/compras.
    goto error
)
if not exist "%REQUISITOS%" (
    echo Falta %REQUISITOS%.
    goto error
)
if not exist ".env" (
    echo Falta el archivo .env de conexion a SAP en la raiz del proyecto.
    goto error
)
if not exist "forecast_app\data\input\fabricantes_repuestos_cerosa.xlsx" (
    echo Falta forecast_app\data\input\fabricantes_repuestos_cerosa.xlsx
    goto error
)

if not exist "%PYTHON_CEROSA%" (
    call :crear_entorno
    if errorlevel 1 goto error
)
fc /b "%REQUISITOS%" "%REQUISITOS_INSTALADOS%" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias de CEROSA...
    "%PYTHON_CEROSA%" -m pip install -r "%REQUISITOS%"
    if errorlevel 1 goto error
    "%PYTHON_CEROSA%" -m pip check
    if errorlevel 1 goto error
    copy /y "%REQUISITOS%" "%REQUISITOS_INSTALADOS%" >nul
    if errorlevel 1 goto error
)

"%PYTHON_CEROSA%" -c "import pyodbc; raise SystemExit(0 if 'ODBC Driver 17 for SQL Server' in pyodbc.drivers() else 'Instala Microsoft ODBC Driver 17 for SQL Server de 64 bits.')"
if errorlevel 1 goto error

if /I "%~1"=="/actualizar" goto actualizar
if not exist "%REPORTE%" goto actualizar
goto iniciar

:actualizar
echo Generando el Excel de Compras desde SAP...
"%PYTHON_CEROSA%" -m scripts.run_master --sin-render
if errorlevel 1 (
    echo Revisa forecast_app\data\output\06_dashboard_compras\ejecucion.log
    goto error
)

:iniciar
echo Abriendo Streamlit para Compras...
"%PYTHON_CEROSA%" -m streamlit run "%APP%" --server.address 127.0.0.1 --server.headless false
if errorlevel 1 goto error
popd
exit /b 0

:crear_entorno
py -3.11 -c "%VERIFICAR_PYTHON%" >nul 2>&1
if not errorlevel 1 (
    py -3.11 -m venv .venv-cerosa
    exit /b
)

for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do (
    if /i not "%%~dpP"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" (
        "%%P" -c "%VERIFICAR_PYTHON%" >nul 2>&1
        if not errorlevel 1 (
            "%%P" -m venv .venv-cerosa
            exit /b
        )
    )
)

"%PYTHON_LOCAL%" -c "%VERIFICAR_PYTHON%" >nul 2>&1
if errorlevel 1 (
    call :instalar_python
    if errorlevel 1 exit /b 1
    "%PYTHON_LOCAL%" -c "%VERIFICAR_PYTHON%"
    if errorlevel 1 (
        echo No se encontro Python 3.11 de 64 bits despues de la instalacion.
        exit /b 1
    )
)
"%PYTHON_LOCAL%" -m venv .venv-cerosa
exit /b

:instalar_python
echo Descargando e instalando Python 3.11 de 64 bits para el usuario actual...
powershell.exe -NoProfile -NonInteractive -Command ^
    "$ErrorActionPreference = 'Stop';" ^
    "$instalador = Join-Path ([IO.Path]::GetTempPath()) ('python-3.11.9-' + [guid]::NewGuid() + '.exe');" ^
    "try {" ^
    "    Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe' -OutFile $instalador;" ^
    "    $firma = Get-AuthenticodeSignature -LiteralPath $instalador;" ^
    "    if ($firma.Status -ne 'Valid' -or $firma.SignerCertificate.Subject -notmatch '(^|,\s*)CN=Python Software Foundation(,|$)') { throw 'La firma del instalador de Python no es valida.' };" ^
    "    $destino = 'TargetDir={0}{1}{0}' -f [char]34, (Split-Path -Parent $env:PYTHON_LOCAL);" ^
    "    $proceso = Start-Process -FilePath $instalador -ArgumentList '/passive', 'InstallAllUsers=0', 'Include_launcher=0', $destino -Wait -PassThru;" ^
    "    if ($proceso.ExitCode -notin 0, 3010) { throw ('El instalador de Python devolvio el codigo ' + $proceso.ExitCode) };" ^
    "} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }" ^
    "finally { if ([IO.File]::Exists($instalador)) { Remove-Item -LiteralPath $instalador -ErrorAction SilentlyContinue } }; exit 0"
if errorlevel 1 (
    echo No se pudo instalar Python 3.11. Revisa el mensaje anterior.
    exit /b 1
)
exit /b 0

:error
echo.
echo El inicio de CEROSA se detuvo. Revisa el mensaje anterior.
pause
popd
exit /b 1
