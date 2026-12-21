"""Ejecutor del Pipeline 05: StatsForecast + LightGBM.

Ubicación: forecast_app/scripts/run_05_forecast_inferencia.py
Ejecución: python forecast_app/scripts/run_05_forecast_inferencia.py

Configura el experimento, ejecuta el orquestador y presenta un resumen en consola.
Para ver cada paso DURANTE la ejecución, usar main_pipeline_con_progreso.py
como main_pipeline.py (incluido por separado, sin cambiar la lógica).
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import traceback

import pandas as pd

# ============================================================
# 1. PREPARAR IMPORTACIONES
# ============================================================
# INPUT: ubicación del archivo ejecutor en forecast_app/scripts/.
# OUTPUT: forecast_app/ disponible para importar pipeline.*.
# Directorio raíz del proyecto



import sys
from pathlib import Path

# Directorio raíz del proyecto
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Permitir importar los módulos del proyecto
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from forecast_app.pipeline.forecast_inferencia import forecast_config as cfg 
from forecast_app.pipeline.forecast_inferencia.lightgbm import config as cfg_lighgbm 
from forecast_app.pipeline.forecast_inferencia.main_pipeline import ejecutar_pipeline_forecast
from forecast_app.pipeline.data_preparation.manufacturer_params import COLUMNA_COBERTURA, RUTA_FABRICANTES
from forecast_app.pipeline.forecast_eda.eda_config import RUTA_INPUT_FORECAST_FILTER

# Si el cluster ya viene en la metadata del Excel de entrada, dejar None.
# Si está en otro archivo, indicar la ruta de un Excel/CSV con:
# unique_id | segmento_cluster (una fila por artículo).
RUTA_CLUSTERS = None


def cargar_clusters(ruta):
    """INPUT: ruta de Excel/CSV o None. OUTPUT: DataFrame de clusters o None."""
    if ruta is None:
        return None
    ruta = Path(ruta)
    if not ruta.is_file():
        raise FileNotFoundError(f"No existe el archivo de clusters: {ruta}")
    if ruta.suffix.lower() == ".csv":
        return pd.read_csv(ruta)
    if ruta.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(ruta)
    raise ValueError("El archivo de clusters debe ser Excel o CSV.")


def main():
    """INPUT: forecast_config + clusters. OUTPUT: dict de resultados del Pipeline 05."""
    print("\n" + "=" * 70, flush=True)
    print("PIPELINE 05 | STATSFORECAST + LIGHTGBM", flush=True)
    print("=" * 70, flush=True)

    print(f"Entrada:                {cfg.INPUT_ARCHIVO_EXCEL}", flush=True)
    print(f"Meses evaluación:       {cfg.MESES_EVALUACION}", flush=True)
    print(f"Meses forecast futuro:  {cfg.MESES_FORECAST_FUTURO}", flush=True)
    print(f"Ventana Dummy:          {cfg.VENTANA_DUMMY}", flush=True)
    print(f"Redondeo evaluación:    {cfg.REDONDEO_EVALUACION}", flush=True)
    print(f"Redondeo operativo:     {cfg.REDONDEO_OPERATIVO}", flush=True)
    print(f"Exportación:            {cfg.RUTA_EXPORTACION}", flush=True)

    if not Path(cfg.INPUT_ARCHIVO_EXCEL).is_file():
        raise FileNotFoundError(f"No existe el Excel de entrada: {cfg.INPUT_ARCHIVO_EXCEL}")

    # ========================================================
    # 2. CONFIGURAR LIGHTGBM Y CARGAR CLUSTERS
    # ========================================================
    # INPUT: LightGBMConfig + RUTA_CLUSTERS (opcional).
    # PROCESO: comprobar horizonte y cargar la tabla de asignaciones.
    # OUTPUT: config_lightgbm; df_segmentos_lightgbm o None.
    print("\n[CONFIGURACIÓN] Preparando LightGBM y clusters...", flush=True)
    config_lightgbm = cfg_lighgbm.LightGBMConfig()
    if config_lightgbm.horizonte_test != cfg.MESES_EVALUACION:
        raise ValueError("El horizonte de test LightGBM debe coincidir con MESES_EVALUACION.")

    df_segmentos_lightgbm = cargar_clusters(RUTA_CLUSTERS)
    if df_segmentos_lightgbm is None:
        print("Clusters: desde metadata (si está disponible).", flush=True)
    else:
        print(f"Clusters cargados: {len(df_segmentos_lightgbm):,} filas", flush=True)

    # ========================================================
    # 3. EJECUTAR PIPELINE PRINCIPAL
    # ========================================================
    # INPUT: configuración + clusters opcionales.
    # PROCESO: evalúa familias, compara el ganador global LightGBM
    #          contra StatsForecast por SKU y genera forecast futuro.
    # OUTPUT: dict con DataFrames, ganador por SKU y rutas exportadas.
    print("\n[EJECUCIÓN] Iniciando el orquestador principal...", flush=True)
    df_coberturas = pd.read_excel(
        RUTA_INPUT_FORECAST_FILTER,
        usecols=["codigo_articulo", COLUMNA_COBERTURA],
        dtype={"codigo_articulo": "string"},
    )
    parametros_fabricantes = pd.read_excel(RUTA_FABRICANTES)
    resultados = ejecutar_pipeline_forecast(
        config_lightgbm=config_lightgbm,
        df_segmentos_lightgbm=df_segmentos_lightgbm,
        df_coberturas=df_coberturas,
        generar_reportes=True,
    )
    with TemporaryDirectory(dir=cfg.RUTA_FORECAST_COMPLETO.parent) as directorio:
        temporal = Path(directorio) / cfg.RUTA_FORECAST_COMPLETO.name
        with pd.ExcelWriter(temporal, engine="openpyxl") as libro:
            resultados["df_forecast_completo"].to_excel(libro, sheet_name="Forecast", index=False)
            parametros_fabricantes.to_excel(libro, sheet_name="Fabricantes", index=False)
        temporal.replace(cfg.RUTA_FORECAST_COMPLETO)
    print(f"Pronósticos completos para recalcular cobertura: {cfg.RUTA_FORECAST_COMPLETO}")

    # ========================================================
    # 4. MOSTRAR RESULTADOS PRINCIPALES
    # ========================================================
    # INPUT: dict resultados del pipeline.
    # OUTPUT: resumen visible en consola, sin recalcular predicciones.
    print("\n" + "=" * 70)
    print("PIPELINE 05 | FINALIZADO")
    print("=" * 70)

    print(f"Artículos originales:   {len(resultados['df_original']):,}")
    print(f"Filas histórico:        {len(resultados['df_inferencia']):,}")
    print(f"Filas entrenamiento:    {len(resultados['df_train']):,}")
    print(f"Filas test:             {len(resultados['df_test']):,}")
    print(f"Modelos StatsForecast:  {resultados['columnas_modelos_evaluar']}")
    print(f"LightGBM ganador TEST:  {resultados['mejor_enfoque_lightgbm_test']}")
    print(f"Artículos seleccionados:{len(resultados['df_best_model']):>8,}")
    print(f"Artículos en resultado: {len(resultados['df_resultado_final']):,}")
    print(f"Archivo exportado:      {resultados.get('ruta_archivo_exportado')}")

    best = resultados["df_best_model"]
    print("\nDistribución por familia:")
    print(best["familia"].value_counts(dropna=False).to_string())
    print("\nDistribución de modelos finales:")
    print(best["best_model"].value_counts(dropna=False).to_string())

    comparacion = resultados.get("df_comparacion_modelos")
    if comparacion is not None and not comparacion.empty:
        victorias = comparacion["familia_ganadora"].eq("LightGBM").sum()
        mejoras_bias = comparacion["mejora_abs"].gt(0).sum()
        print("\nComparación frente a StatsForecast (mismo test):")
        print(f"Artículos asignados a LightGBM: {victorias:,} de {len(comparacion):,}")
        print(f"Porcentaje asignado:            {100 * victorias / len(comparacion):.1f}%")
        print(f"Artículos con menor bias absoluto en LightGBM: {mejoras_bias:,}")
        print(f"Mejora absoluta acumulada*:    {comparacion['mejora_abs'].sum():,.2f}")
        print("* Suma descriptiva; revisar unidades físicas antes de interpretarla.")

    return resultados


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("\nERROR AL EJECUTAR EL PIPELINE 05:\n", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)
