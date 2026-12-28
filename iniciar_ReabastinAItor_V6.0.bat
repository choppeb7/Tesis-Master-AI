@echo off
setlocal EnableExtensions
pushd "%~dp0" || exit /b 1
title CEROSA - Compras
set "PYTHONUTF8=1"
set "MPLBACKEND=Agg"
set "APP=streamlit_app\reabastecimiento.py"
set "PYTHON_CEROSA=.venv-cerosa\Scripts\python.exe"
set "PYTHON_LOCAL=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
set "VERIFICAR_PYTHON=import struct, sys; sys.exit(0 if sys.version_info[:2] == (3, 11) and struct.calcsize('P') == 8 else 1)"
set "REQUISITOS=streamlit_app\requirements.txt"
set "REQUISITOS_INSTALADOS=.venv-cerosa\.requirements-instalados.txt"
set "REPORTE=forecast_app\data\output\06_dashboard_compras\reporte_compras_final.xlsx"

echo [Inicio] Comprobando los archivos de ReabastinAItor V6.0...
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

echo [Python] Comprobando el entorno .venv-cerosa...
"%PYTHON_CEROSA%" -c "%VERIFICAR_PYTHON%" >nul 2>&1 || (
    if exist ".venv-cerosa" (
        echo El entorno de Python no funciona en este equipo. Se guardara como respaldo.
        ren ".venv-cerosa" ".venv-cerosa-respaldo-%RANDOM%-%RANDOM%" || goto error
    )
    call :crear_entorno || goto error
    "%PYTHON_CEROSA%" -c "%VERIFICAR_PYTHON%" || (
        echo No se pudo verificar el entorno de Python de CEROSA.
        goto error
    )
)
echo [Python] Entorno listo con Python 3.11 de 64 bits.

fc /b "%REQUISITOS%" "%REQUISITOS_INSTALADOS%" >nul 2>&1
if errorlevel 1 (
    echo [Dependencias] Instalando paquetes desde %REQUISITOS%...
    "%PYTHON_CEROSA%" -m pip install -r "%REQUISITOS%"
    if errorlevel 1 goto error
    echo [Dependencias] Verificando los paquetes instalados...
    "%PYTHON_CEROSA%" -m pip check
    if errorlevel 1 goto error
    copy /y "%REQUISITOS%" "%REQUISITOS_INSTALADOS%" >nul
    if errorlevel 1 goto error
) else (
    echo [Dependencias] Se reutilizan los paquetes instalados.
)

echo [ODBC] Comprobando Microsoft ODBC Driver 17 for SQL Server...
"%PYTHON_CEROSA%" -c "import pyodbc; raise SystemExit(0 if 'ODBC Driver 17 for SQL Server' in pyodbc.drivers() else 'Instala Microsoft ODBC Driver 17 for SQL Server de 64 bits.')"
if errorlevel 1 goto error

if /I "%~1"=="/actualizar" goto actualizar
if not exist "%REPORTE%" goto actualizar
echo [Compras] Se reutiliza el informe existente.
goto iniciar

:actualizar
echo [Compras] Generando el Excel desde SAP con los pasos 01 a 06...
"%PYTHON_CEROSA%" -m scripts.run_master --sin-render
if errorlevel 1 (
    echo Revisa forecast_app\data\output\06_dashboard_compras\ejecucion.log
    goto error
)

:iniciar
echo [Streamlit] Iniciando el panel local de Compras...
"%PYTHON_CEROSA%" -m streamlit run "%APP%" --server.address 127.0.0.1 --server.headless false
if errorlevel 1 goto error
popd
exit /b 0

:crear_entorno
echo [Python] Buscando Python 3.11 de 64 bits en este equipo...
py -3.11 -c "%VERIFICAR_PYTHON%" >nul 2>&1 && (
    echo [Python] Version compatible detectada con py. Creando .venv-cerosa...
    py -3.11 -m venv .venv-cerosa || exit /b 1
    exit /b 0
)

for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do (
    if /i not "%%~dpP"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" (
        "%%P" -c "%VERIFICAR_PYTHON%" >nul 2>&1 && (
            echo [Python] Version compatible detectada en PATH. Creando .venv-cerosa...
            "%%P" -m venv .venv-cerosa || exit /b 1
            exit /b 0
        )
    )
)

"%PYTHON_LOCAL%" -c "%VERIFICAR_PYTHON%" >nul 2>&1 || (
    echo [Python] No se encontro una version compatible. Se usara el instalador oficial.
    call :instalar_python || exit /b 1
    "%PYTHON_LOCAL%" -c "%VERIFICAR_PYTHON%" || (
        echo No se encontro Python 3.11 de 64 bits despues de la instalacion.
        exit /b 1
    )
)
echo [Python] Creando .venv-cerosa con Python de la carpeta local del usuario...
"%PYTHON_LOCAL%" -m venv .venv-cerosa || exit /b 1
exit /b 0

:instalar_python
echo [Python] Descargando Python 3.11.9 de 64 bits desde python.org...
powershell.exe -NoProfile -NonInteractive -Command ^
    "$ErrorActionPreference = 'Stop';" ^
    "$instalador = Join-Path ([IO.Path]::GetTempPath()) ('python-3.11.9-' + [guid]::NewGuid() + '.exe');" ^
    "try {" ^
    "    Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe' -OutFile $instalador;" ^
    "    Write-Host '[Python] Descarga completa. Verificando la firma del instalador...';" ^
    "    $firma = Get-AuthenticodeSignature -LiteralPath $instalador;" ^
    "    if ($firma.Status -ne 'Valid' -or $firma.SignerCertificate.Subject -notmatch '(^|,\s*)CN=Python Software Foundation(,|$)') { throw 'La firma del instalador de Python no es valida.' };" ^
    "    $destino = 'TargetDir={0}{1}{0}' -f [char]34, (Split-Path -Parent $env:PYTHON_LOCAL);" ^
    "    Write-Host '[Python] Instalando para el usuario actual...';" ^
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
