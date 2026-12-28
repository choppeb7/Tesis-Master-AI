@echo off
setlocal EnableExtensions
pushd "%~dp0" || exit /b 1
title CEROSA - Compras
set "PYTHONUTF8=1"
set "MPLBACKEND=Agg"
set "APP=streamlit_app\reabastecimiento.py"
set "PYTHON_CEROSA=.venv-cerosa\Scripts\python.exe"
set "MARCA_ENV=.venv-cerosa\.dependencias-v1"
set "REPORTE=forecast_app\data\output\06_dashboard_compras\reporte_compras_final.xlsx"

if not exist "%APP%" (
    echo Coloca este archivo junto a la carpeta streamlit_app, en la raiz de cerosa/compras.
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
    py -3.11 -c "import struct; assert struct.calcsize('P') == 8"
    if errorlevel 1 (
        echo Instala Python 3.11 de 64 bits con el lanzador py y vuelve a ejecutar.
        goto error
    )
    py -3.11 -m venv .venv-cerosa
    if errorlevel 1 goto error
)
if not exist "%MARCA_ENV%" (
    echo Instalando dependencias de CEROSA...
    "%PYTHON_CEROSA%" -m pip install ^
        streamlit==1.58.0 pandas==2.3.3 numpy==2.4.4 openpyxl==3.1.5 ^
        matplotlib==3.10.9 seaborn==0.13.2 plotly==7.0.0 ^
        scikit-learn==1.9.0 joblib==1.5.3 ^
        statsforecast==2.1.1 lightgbm==4.7.0 mlforecast==1.1.0 ^
        python-dateutil==2.9.0.post0 python-dotenv==1.2.2 ^
        pyodbc==5.3.0 SQLAlchemy==2.0.49 requests==2.34.2 psycopg[binary]==3.3.10
    if errorlevel 1 goto error
    "%PYTHON_CEROSA%" -m pip check
    if errorlevel 1 goto error
    echo OK>"%MARCA_ENV%"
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

:error
echo.
echo El inicio de CEROSA se detuvo. Revisa el mensaje anterior.
pause
popd
exit /b 1
