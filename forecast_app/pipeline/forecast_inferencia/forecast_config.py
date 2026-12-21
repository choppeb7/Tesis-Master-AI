from pathlib import Path
# ============================================================
# 1. RUTAS Y ARCHIVOS
# ============================================================

# Este archivo está ubicado en:
# forecast_app/pipeline/forecast_eda/eda_config.py
#
# parents[0] -> forecast_eda
# parents[1] -> pipeline
# parents[2] -> forecast_app
# parents[3] -> raíz del proyecto Tesis-Master-AI

PROJECT_ROOT = Path(__file__).resolve().parents[3]
FORECAST_APP_DIR = PROJECT_ROOT / "forecast_app"

DATA_DIR = FORECAST_APP_DIR / "data"
INPUT_DIR = DATA_DIR / "input"
OUTPUT_DIR = DATA_DIR / "output"

REPORTS_DIR = FORECAST_APP_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures" / "05_forecast_inferencia"
TABLES_DIR = REPORTS_DIR / "tables" / "05_forecast_inferencia"
RUTA_FORECAST_COMPLETO = TABLES_DIR / "09_forecast_futuro_completo.xlsx"



INPUT_ARCHIVO_EXCEL = (
    OUTPUT_DIR
    / "pipeline04_clusters_consolidados.xlsx"
)

RUTA_EXPORTACION = (
    OUTPUT_DIR
    / "pipeline05_resultados_forecast_inferencia.xlsx"
)


NOMBRE_HOJA_EXPORTACION = "resultado_forecast"

from forecast_app.pipeline.forecast_eda.eda_config import MESES_EVALUACION
from forecast_app.pipeline.data_preparation.manufacturer_params import MAX_MESES_COBERTURA
# ============================================================
# 2. VENTANAS TEMPORALES
# ============================================================

FRECUENCIA = "ME"

MESES_ENTRENAMIENTO = None
MESES_FORECAST_FUTURO = MAX_MESES_COBERTURA

VENTANA_DUMMY = 24
NOMBRE_MODELO_DUMMY = "dummy_promedio_train"


# ============================================================
# 3. MODELOS A EVALUAR
# ============================================================

INCLUIR_MODELOS_STATS = True
INCLUIR_DUMMY = True


# ============================================================
# 4. REDONDEO DE PREDICCIONES
# ============================================================

REDONDEO_EVALUACION = None
REDONDEO_OPERATIVO = "ceil"
