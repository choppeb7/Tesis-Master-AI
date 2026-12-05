from pathlib import Path
import pandas as pd
import sys
import numpy as np

# ============================================================
# AJUSTE DE RUTA PARA IMPORTAR forecast_app
# ============================================================
PROJECT_ROOT = Path(__file__).resolve().parents[3]
FORECAST_APP_DIR = PROJECT_ROOT / 'forecast_app'
if str(FORECAST_APP_DIR) not in sys.path:
    sys.path.insert(0, str(FORECAST_APP_DIR))

from pipeline.forecast_inferencia import forecast_config as cfg
from pipeline.forecast_inferencia.data_loader import cargar_matriz_ventas
from pipeline.forecast_inferencia.preprocessing import preparar_formato_forecast_y_metadata
from pipeline.forecast_inferencia.train_test_split import separar_train_test_df_inferencia
from pipeline.forecast_inferencia.evaluation_dataset import generar_df_eval_long
from pipeline.forecast_inferencia.metrics import evaluando_metricas_por_articulo_modelo
from pipeline.forecast_inferencia.model_selection import mejor_modelo_por_articulo
from pipeline.forecast_inferencia.visualization_data import construir_df_forecast_visualizacion
from pipeline.forecast_inferencia.export_results import (
    agregar_forecast_todos_los_articulos,
    exportar_dataframe_excel,
    exportar_tablas_forecast,
)
from pipeline.forecast_inferencia.forecast_charts import guardar_graficos_forecast
from pipeline.forecast_inferencia.forecast_analysis import resumir_dummy_por_categoria_wape
from pipeline.forecast_inferencia.comparison_models import comparar_statsforecast_lightgbm
from pipeline.forecast_inferencia.lightgbm.pipeline import ejecutar_pipeline_lightgbm
from pipeline.forecast_inferencia.lightgbm.models import entrenar_predecir_tres_enfoques


def adjuntar_segmentos(df, df_segmentos, columna_segmento):
    """Asocia a cada fila mensual el cluster fijo de su artículo.

    INPUT:
        df (DataFrame): unique_id | ds | y | ...
            Una fila por artículo y mes; puede contener el cluster.
        df_segmentos (DataFrame o None): unique_id | segmento_cluster
            Una fila por artículo; None solo si df ya trae el cluster.
        columna_segmento (str): nombre de la columna, p. ej. "segmento_cluster".

    PROCESO: comprueba la asignación y hace merge many_to_one por unique_id.
    OUTPUT: DataFrame original + columna_segmento, sin agregar filas.
    """
    if columna_segmento in df.columns:
        if df[columna_segmento].isna().any():
            raise ValueError("Hay artículos sin cluster en el histórico.")
        return df.copy()

    if df_segmentos is None:
        raise ValueError("Falta la tabla unique_id | segmento_cluster para LightGBM.")

    columnas = ["unique_id", columna_segmento]
    mapa = df_segmentos[columnas].drop_duplicates()
    if mapa["unique_id"].duplicated().any():
        raise ValueError("Hay artículos asignados a más de un cluster.")

    resultado = df.merge(mapa, on="unique_id", how="left", validate="many_to_one")
    if resultado[columna_segmento].isna().any():
        raise ValueError("Faltan clusters para algunos artículos.")
    return resultado

def incorporar_forecast_lightgbm(
    df_forecast_visual, df_historico_cluster, df_best_model,
    mejor_enfoque_lightgbm_test, config_lightgbm,
    meses_forecast_futuro, redondeo_operativo,
):
    """Sustituye solo el forecast futuro de los SKU ganados por LightGBM.

    INPUT:
        df_forecast_visual (DataFrame): unique_id | ds | y_pred | periodo | ...
            Incluye histórico, evaluación y filas "Forecast futuro" de StatsForecast.

        df_historico_cluster (DataFrame): unique_id | ds | y | segmento_cluster
            Todo el histórico disponible, incluido el antiguo test.

        df_best_model (DataFrame): unique_id | familia | best_model | ...
            Una fila por artículo, seleccionado al comparar familias.

        mejor_enfoque_lightgbm_test (str): un único ganador GLOBAL A/B/C de test.

        config_lightgbm: configuración de entrenamiento/predicción LightGBM.

        meses_forecast_futuro (int): número de meses futuros a pronosticar.
        redondeo_operativo (str o None): "ceil", "round", "none" o None.

    PROCESO: verifica que todos los SKU LightGBM usan el mismo enfoque;
        reentrena solo ese enfoque (y su respaldo A si C lo requiere),
        y reemplaza exclusivamente las filas futuras de esos SKU.
    OUTPUT:
        visual (DataFrame): mismas columnas que df_forecast_visual;
            futuro de SKU LightGBM sustituido, resto sin cambios.
        modelos (dict): modelos del enfoque ganador y posibles dependencias,
            o None si no aplica.
        resumen (objeto de entrenamiento): resumen devuelto por models.py,
            o None si ningún artículo tiene asignación LightGBM.
    """
    seleccion = df_best_model.loc[
        df_best_model["familia"].eq("LightGBM"), ["unique_id", "best_model"]
    ].rename(columns={"best_model": "modelo"})

    if seleccion.empty:
        return df_forecast_visual, None, None

    if not seleccion["modelo"].eq(mejor_enfoque_lightgbm_test).all():
        raise ValueError("Los artículos LightGBM no comparten el ganador global de test.")

    # Reentrenar solo el ganador global con el histórico completo (incluye test).
    pred, modelos, resumen = entrenar_predecir_tres_enfoques(
        df_historico_cluster,
        meses_forecast_futuro,
        config_lightgbm,
        modelos_a_entrenar=[mejor_enfoque_lightgbm_test],
    )
    pred = pred.merge(seleccion, on=["unique_id", "modelo"], how="inner")

    if (pred.duplicated(["unique_id", "ds"]).any()
            or len(pred) != len(seleccion) * meses_forecast_futuro):
        raise ValueError("Las predicciones futuras LightGBM están incompletas o duplicadas.")

    pred["y_pred"] = pred["y_pred"].clip(lower=0)
    if redondeo_operativo == "ceil":
        pred["y_pred"] = np.ceil(pred["y_pred"])
    elif redondeo_operativo == "round":
        pred["y_pred"] = np.rint(pred["y_pred"])
    elif redondeo_operativo not in (None, "none"):
        raise ValueError(f"Redondeo no reconocido: {redondeo_operativo}")

    # Verificar que el futuro LightGBM corresponde a las mismas fechas que StatsForecast.
    futuro_stats = df_forecast_visual.loc[
        df_forecast_visual["periodo"].eq("Forecast futuro")
        & df_forecast_visual["unique_id"].isin(seleccion["unique_id"]),
        ["unique_id", "ds"],
    ].copy()
    pred["ds"] = pd.to_datetime(pred["ds"])
    futuro_stats["ds"] = pd.to_datetime(futuro_stats["ds"])
    claves_pred = pd.MultiIndex.from_frame(pred[["unique_id", "ds"]])
    claves_stats = pd.MultiIndex.from_frame(futuro_stats[["unique_id", "ds"]])
    if (len(claves_pred) != len(claves_stats)
            or not claves_pred.difference(claves_stats).empty
            or not claves_stats.difference(claves_pred).empty):
        raise ValueError("Las fechas futuras de StatsForecast y LightGBM no coinciden.")

    # Solo sustituir el futuro: mantener histórico y predicciones de evaluación.
    # Eliminar únicamente los pronósticos futuros de los artículos
    # ganados por LightGBM. Conservar todo lo demás.

    visual = df_forecast_visual[
    ~(
        (df_forecast_visual["periodo"] == "Forecast futuro")
        & (df_forecast_visual["unique_id"].isin(seleccion["unique_id"]))
    )
    ].copy()
    # 1. Identificar las nuevas predicciones como forecast futuro.
    pred["periodo"] = "Forecast futuro"

    # 2. Incorporar las predicciones LightGBM a las filas conservadas.
    visual = pd.concat(
    [visual, pred],
    ignore_index=True
    )

    # 3. Ordenar por artículo y fecha.
    visual = visual.sort_values(
    ["unique_id", "ds"]
    ).reset_index(drop=True)

    return visual, modelos, resumen



def ejecutar_pipeline_forecast(
    ruta_excel=cfg.INPUT_ARCHIVO_EXCEL,
    meses_evaluacion=cfg.MESES_EVALUACION,
    meses_forecast_futuro=cfg.MESES_FORECAST_FUTURO,
    ventana_dummy=cfg.VENTANA_DUMMY,
    redondeo_evaluacion=cfg.REDONDEO_EVALUACION,
    redondeo_operativo=cfg.REDONDEO_OPERATIVO,
    ruta_exportacion=cfg.RUTA_EXPORTACION,
    generar_reportes=True,
    config_lightgbm=None,
    df_segmentos_lightgbm=None
    ):
        # =================================================
        # 1. Cargar dataframe original
        # =================================================
        ##ruta_excel_matriz = "./Datos/df_matriz_ventas_articulos_forecast.xlsx"
        df = cargar_matriz_ventas(ruta_excel)

        # =================================================
        # 2. Preparar formato forecast y metadata desde df original
        # =================================================
        # Esta función toma el dataframe original en formato ancho:
        #
        # codigo_articulo | descripcion | venta_2024_01 | ... | venta_2026_07
        #
        # y genera:
        #
        # df_historico: unique_id | ds | y
        # df_metadata_articulos
        # metadata_por_articulo
        # mapa_fechas
        # columnas_venta
        # ------------------------------------------------------------

        (df_historico, df_metadata_articulos, metadata_por_articulo, mapa_fechas, columnas_venta) = preparar_formato_forecast_y_metadata(df_ventas=df, columna_codigo="codigo_articulo")

        # =================================================
        # 3. SEPARAR TRAIN / TEST
        # =================================================
        # INPUT: df_historico -> unique_id | ds | y; meses_evaluacion -> int.
        # PROCESO: separa cronológicamente los últimos meses para evaluar.
        # OUTPUT: df_train/df_test -> unique_id | ds | y (series por período)
        #         info_split -> información temporal del corte.
        df_train, df_test, info_split = separar_train_test_df_inferencia(
            df_inferencia=df_historico,
            meses_evaluacion=meses_evaluacion,
            meses_entrenamiento=None,
        )

        # ============================================================
        # 4. Generar df_eval_long
        # ============================================================
        # INPUT: df_train/df_test -> unique_id | ds | y; freq="ME"; dummy y redondeo.
        
        # PROCESO: ajusta/evalúa modelos StatsForecast y dummy contra test.
        # OUTPUT: df_eval_long -> unique_id | ds | y | modelo | y_pred

        #         df_eval_wide -> una fila por unique_id/fecha y columnas por modelo

        #         columnas_modelos_evaluar -> list[str] de nombres de modelos.
        #
        # y sirve como input directo para calcular métricas.
        # ------------------------------------------------------------

        df_eval_long, df_eval_wide, columnas_modelos_evaluar = generar_df_eval_long(
            df_train=df_train,
            df_test=df_test,
            freq="ME",
            incluir_modelos_stats=True,
            incluir_dummy=True,
            ventana_dummy=ventana_dummy,
            redondeo=redondeo_evaluacion
        )

        # =================================================
        # 5. MÉTRICAS Y GANADOR STATSFORECAST POR ARTÍCULO
        #================================================
        # INPUT: df_eval_long -> unique_id | ds | y | modelo | y_pred.
        # PROCESO: calcula errores individuales y elige el mejor StatsForecast por SKU.
        # OUTPUT: df_metricas -> unique_id | modelo | WAPE_ranking |
        #         bias_total_abs_periodo_evaluacion | RMSE | ... (SKU/modelo)
        #         df_best_stats -> unique_id | best_model | WAPE_ranking |
        #         bias_total_abs_periodo_evaluacion | sesgo | ... (una fila/SKU)
        #         df_best_model -> copia inicial con familia="StatsForecast".
        df_metricas = evaluando_metricas_por_articulo_modelo(df_eval_long)
        df_best_stats = mejor_modelo_por_articulo(df_metricas)
        df_best_model = df_best_stats.copy()
        df_best_model["familia"] = "StatsForecast"

        # =================================================
        # 5. ELEGIR UN LIGHTGBM GLOBAL EN TEST Y COMPARAR POR SKU
        # =================================================
        # INPUT: df_train/df_test -> unique_id | ds | y;
        #        df_segmentos_lightgbm -> unique_id | segmento_cluster (opcional);
        #        config_lightgbm -> parámetros y columna_segmento.
        # PROCESO: evalúa A/B/C y elige UNA metodología global por menor error
        #          operativo en test; compara sus errores por SKU con StatsForecast.
        # OUTPUT: resultados_lightgbm -> dict con metricas_test global/articulos/segmentos
        #         mejor_enfoque_lightgbm_test -> str (A, B o C)
        #         df_comparacion_modelos -> unique_id | modelo_stats | modelo_lightgbm |
        #                                  error_stats | error_lightgbm | mejora_abs | mejora_pct | ...
        #         df_best_model -> unique_id | familia | best_model | WAPE_ranking |
        #                          bias_total_abs_periodo_evaluacion | ... (una fila/SKU)
        #         df_inferencia_cluster -> unique_id | ds | y | segmento_cluster
        #         Sin config_lightgbm: resultados_lightgbm=None; se conserva StatsForecast.
        resultados_lightgbm = None
        mejor_enfoque_lightgbm_test = None
        df_comparacion_modelos = None
        df_historico_cluster = None

        if config_lightgbm is not None:
            segmento = config_lightgbm.columna_segmento
            if config_lightgbm.horizonte_test != meses_evaluacion:
                raise ValueError("El horizonte de test LightGBM debe coincidir con meses_evaluacion.")

            if df_segmentos_lightgbm is None and segmento in df_metadata_articulos.columns:
                df_segmentos_lightgbm = df_metadata_articulos[["unique_id", segmento]]

            df_historico_cluster = adjuntar_segmentos(
                df_historico, df_segmentos_lightgbm, segmento
            )
            df_train_cluster = adjuntar_segmentos(df_train, df_segmentos_lightgbm, segmento)
            
            resultados_lightgbm = ejecutar_pipeline_lightgbm(
                df_train=df_train_cluster, df_test=df_test, config=config_lightgbm
            )
            # Elegir el único ganador global de A/B/C con las métricas de TEST.
            metricas_globales_test = resultados_lightgbm["metricas_test"]["global"]
            mejor_enfoque_lightgbm_test = metricas_globales_test.sort_values(
                ["error_horizonte_total", "WAPE", "RMSE", "modelo"],
                na_position="last",
            ).iloc[0]["modelo"]

            # Comparar ese MISMO enfoque con StatsForecast, artículo por artículo.
            df_comparacion_modelos, df_best_model = comparar_statsforecast_lightgbm(
                df_best_stats=df_best_stats,
                df_metricas_lightgbm_test=resultados_lightgbm["metricas_test"]["articulos"],
                mejor_enfoque_lightgbm_test=mejor_enfoque_lightgbm_test,
            )

        # =================================================
        # 6. CLASIFICAR WAPE Y ENRIQUECER METADATA
        # =================================================
        # INPUT: df_best_model -> unique_id | familia | best_model | WAPE_ranking | ...;
        #        df_metadata_articulos -> unique_id | atributos estáticos.
        # PROCESO: clasifica WAPE en intervalos y añade la selección a la metadata.
        # OUTPUT: df_best_model += WAPE_categoria; df_metadata_articulos += ganador/métricas
        #         metadata_por_articulo -> dict {unique_id: {atributos + selección}}.
        wape = pd.to_numeric(df_best_model["WAPE_ranking"], errors="coerce")
        categorias = pd.cut(
            wape.where(np.isfinite(wape)),
            bins=[0, 25, 50, 100, 150, np.inf],
            labels=["0-25% | muy bueno", "25-50% | bueno", "50-100% | regular",
                    "100-150% | malo", "150%+ | muy malo"],
            include_lowest=True,
        ).astype("string")
        df_best_model["WAPE_categoria"] = categorias.mask(
            np.isinf(wape), "Infinito"
        ).fillna("Sin dato")

        columnas_meta = ["unique_id", "familia", "best_model", "WAPE_ranking",
                        "bias_total_abs_periodo_evaluacion"]
        if "sesgo" in df_best_model.columns:
            columnas_meta.append("sesgo")
        df_metadata_articulos = df_metadata_articulos.merge(
            df_best_model[columnas_meta], on="unique_id", how="left", validate="one_to_one"
        )
        metadata_por_articulo = df_metadata_articulos.set_index("unique_id").to_dict("index")

        # =================================================
        # 7. GENERAR FORECAST FUTURO POR FAMILIA
        # =================================================
        # INPUT: df_inferencia -> unique_id | ds | y (todo el histórico);
        #        df_best_stats -> unique_id | best_model (para rutina StatsForecast);
        #        df_best_model -> unique_id | familia | best_model (selección final).

        # PROCESO: construye futuro StatsForecast y reemplaza las filas de los SKU
        #          LightGBM reentrenando solo el ganador global de test.

        # OUTPUT: df_forecast_visual -> unique_id | ds | y_pred | periodo | ...;
        #         info_visual -> metadatos de visualización;
        #         modelos_lightgbm_futuro/resumen_lightgbm_futuro -> objetos o None.
        df_forecast_visual, info_visual = construir_df_forecast_visualizacion(
            df_inferencia=df_historico,
            df_best_model=df_best_stats[["unique_id", "best_model"]],
            meses_evaluacion=meses_evaluacion,
            meses_forecast_futuro=meses_forecast_futuro,
            freq="ME", redondeo=redondeo_operativo,
        )

        modelos_lightgbm_futuro = None
        resumen_lightgbm_futuro = None
        if resultados_lightgbm is not None:
            (df_forecast_visual, modelos_lightgbm_futuro, resumen_lightgbm_futuro) = incorporar_forecast_lightgbm(df_forecast_visual, 
                                                                                                                df_historico_cluster, 
                                                                                                                df_best_model, 
                                                                                                                mejor_enfoque_lightgbm_test, 
                                                                                                                config_lightgbm, 
                                                                                                                meses_forecast_futuro, 
                                                                                                                redondeo_operativo,
            )

        # =================================================
        # 8. INTEGRAR PRONÓSTICOS EN LA MATRIZ ORIGINAL
        # =================================================
        # INPUT: df (Excel original), df_best_model -> unique_id | familia | best_model |
        #        WAPE_ranking | WAPE_categoria; df_forecast_visual -> unique_id | ds |
        #        y_pred | periodo.
        # PROCESO: incorpora ganadores a la matriz y convierte el forecast futuro a ancho.
        # OUTPUT: df_base_resultado -> matriz original + familia/ganador/WAPE;
        #         df_resultado_final -> matriz con columnas de forecast futuro;
        #         df_forecast_wide -> forecast por artículo en formato ancho;
        #         columnas_forecast -> list[str] con nombres de columnas futuras.
        df_base_resultado = df.merge(
            df_best_model[["unique_id", "familia", "best_model", "WAPE_ranking",
                        "WAPE_categoria"]].rename(columns={"unique_id": "codigo_articulo"}),
            on="codigo_articulo", how="left", validate="one_to_one",
        )
        df_resultado_final, df_forecast_wide, columnas_forecast = agregar_forecast_todos_los_articulos(
            df=df_base_resultado, df_forecast=df_forecast_visual,
            columna_codigo_df="codigo_articulo", columna_id_forecast="unique_id",
            columna_fecha="ds", columna_prediccion="y_pred",
            columna_periodo="periodo", valor_periodo_forecast="Forecast futuro",
            redondeo=redondeo_operativo,
        )

        # =================================================
        # 9. EXPORTAR Y DEVOLVER RESULTADOS
        # =================================================
        # INPUT: df_resultado_final -> matriz original + pronósticos;
        #        ruta_exportacion -> str/Path/None; generar_reportes -> bool.
        # PROCESO: exporta Excel final; opcionalmente tablas/figuras de análisis.
        # OUTPUT: ruta_archivo_exportado -> Path o None; resultados -> dict:
        #         históricos/evaluación: df_inferencia, df_train, df_test,
        #             df_eval_long, df_metricas, df_best_model_statsforecast;
        #         LightGBM/comparación: resultados_lightgbm,
        #             mejor_enfoque_lightgbm_test, df_comparacion_modelos,
        #             df_best_model, modelos_lightgbm_futuro;
        #         futuro/exportación: df_forecast_visual, df_forecast_wide,
        #             df_resultado_final, columnas_forecast, ruta_archivo_exportado;
        #         metadata/control: df_metadata_articulos, info_split, info_visual, ...
        ruta_archivo_exportado = None
        if ruta_exportacion is not None:
            ruta_archivo_exportado = exportar_dataframe_excel(
                df_exportar=df_resultado_final,
                ruta_exportacion=ruta_exportacion,
                nombre_hoja="resultado_forecast", index=False,
            )

        resultados = {
            "df_original": df,
            "df_inferencia": df_historico,
            "df_train": df_train,
            "df_test": df_test,
            "df_eval_long": df_eval_long,
            "df_eval_wide": df_eval_wide,
            "df_metricas": df_metricas,
            "df_best_model_statsforecast": df_best_stats,
            "resultados_lightgbm": resultados_lightgbm,
            "mejor_enfoque_lightgbm_test": mejor_enfoque_lightgbm_test,
            "df_comparacion_modelos": df_comparacion_modelos,
            "df_best_model": df_best_model,
            "modelos_lightgbm_futuro": modelos_lightgbm_futuro,
            "resumen_lightgbm_futuro": resumen_lightgbm_futuro,
            "df_metadata_articulos": df_metadata_articulos,
            "metadata_por_articulo": metadata_por_articulo,
            "df_forecast_visual": df_forecast_visual,
            "df_forecast_wide": df_forecast_wide,
            "df_resultado_final": df_resultado_final,
            "columnas_modelos_evaluar": columnas_modelos_evaluar,
            "columnas_forecast": columnas_forecast,
            "mapa_fechas": mapa_fechas,
            "columnas_venta": columnas_venta,
            "info_split": info_split,
            "info_visual": info_visual,
            "ruta_archivo_exportado": ruta_archivo_exportado,
            "df_dummy_por_categoria_wape": resumir_dummy_por_categoria_wape(df_best_model),
        }
        if generar_reportes:
            exportar_tablas_forecast(resultados)
            guardar_graficos_forecast(resultados)
        return resultados




