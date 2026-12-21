
from dataclasses import dataclass, field

from .. import forecast_config as cfg
#Preparar las carpetas EXACTAS del Pipeline Lightgbm para exportación de data de tablas y figuras

from pathlib import Path

# =====================================================
# RUTAS DE REPORTES LIGHTGBM
# =====================================================

# Raíz de la aplicación forecast_app
FORECAST_APP_DIR = Path(__file__).resolve().parents[3]

# Carpeta principal de reportes
REPORTS_DIR = FORECAST_APP_DIR / "reports"

# Carpetas específicas de LightGBM
TABLAS_LIGHTGBM = (
    REPORTS_DIR / "tables" / "05_forecast_inferencia" / "lightGBM"
)

FIGURAS_LIGHTGBM = (
    REPORTS_DIR / "figures" / "05_forecast_inferencia" / "lightGBM"
)


def obtener_rutas_exportacion_lightgbm(nombre_archivo):
    """
    Crear carpetas y definir las rutas de exportación
    del reporte global de LightGBM.
    """

    # 1. Crear las carpetas si todavía no existen.
    TABLAS_LIGHTGBM.mkdir(parents=True, exist_ok=True)
    FIGURAS_LIGHTGBM.mkdir(parents=True, exist_ok=True)

    # 2. Definir el nombre del Excel.
    ruta_tabla = (
        TABLAS_LIGHTGBM / f"{nombre_archivo}_.xlsx"
    )

    # 3. Definir el nombre de la figura.
    ruta_figura = (
        FIGURAS_LIGHTGBM / f"{nombre_archivo}_.png"
    )

    # 4. Devolver ambas rutas.
    return ruta_tabla, ruta_figura

MODELO_A = "A_LightGBM_Global_sin_Cluster"
MODELO_B = "B_LightGBM_Global_con_Cluster"
MODELO_C = "C_LightGBM_por_Cluster_Hibrido"
MODELOS = (MODELO_A, MODELO_B, MODELO_C)

NOMBRES = {
    MODELO_A: "A - Global sin clúster",
    MODELO_B: "B - Global con clúster",
    MODELO_C: "C - Por clúster (híbrido)",
}


@dataclass
class LightGBMConfig:
    """
    Configuración experimental del motor LightGBM.

    Los parámetros comunes del Pipeline 05 se reutilizan
    desde forecast_config.py.
    """

    # Parámetros temporales compartidos con el Pipeline 05
    frecuencia: str = cfg.FRECUENCIA
    horizonte_test: int = cfg.MESES_EVALUACION
    horizonte_futuro: int = cfg.MESES_FORECAST_FUTURO

    # Parámetros para el módulo de validación histórica, fuera del Pipeline 05.
    horizonte_validacion: int = 6
    ventanas_validacion: int = 1

    # Variables temporales utilizadas en LightGBM
    lags: tuple = (1, 2, 3, 6)
    ventanas_media: tuple = (3, 6)

    # Configuración de clustering
    columna_segmento: str = "segmento_cluster"
    columna_grupo_unidad: str = "grupo_unidad"
    min_articulos_cluster: int = 8

    # Hiperparámetros de LightGBM
    parametros_modelo: dict = field(
        default_factory=lambda: {
            "objective": "tweedie",
            "tweedie_variance_power": 1.5,
            "n_estimators": 120,
            "learning_rate": 0.05,
            "num_leaves": 15,
            "max_depth": 4,
            "min_child_samples": 3,
            "reg_lambda": 1.0,
            "verbosity": -1,
            "random_state": 42,
            "n_jobs": 1
        }
    )
