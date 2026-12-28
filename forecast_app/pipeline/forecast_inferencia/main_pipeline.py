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
from pipeline.data_preparation.manufacturer_params import COLUMNA_COBERTURA, mascara_meses_cobertura
from pipeline.forecast_eda.ventas_forecast import (
    COLUMNA_DIFERENCIA_NOTA,
    COLUMNA_MESES_DIFERENCIA_NOTA,
    COLUMNA_MESES_TEST,
    PREFIJO_REENTRENAMIENTO,
    validar_corte_ventas_forecast,
)
from pipeline.forecast_inferencia.data_loader import cargar_matriz_ventas
from pipeline.forecast_inferencia.preprocessing import preparar_formato_forecast_y_metadata
from pipeline.forecast_inferencia.train_test_split import separar_train_test_df_inferencia
from pipeline.forecast_inferencia.evaluation_dataset import (
    generar_df_eval_long,
    redondear_predicciones_evaluacion,
    validar_cobertura_evaluacion,
)
from pipeline.forecast_inferencia.metrics import evaluando_metricas_por_articulo_modelo
from pipeline.forecast_inferencia.model_selection import (
    COLUMNA_BIAS_ABSOLUTO,
    mejor_modelo_por_articulo,
)
from pipeline.forecast_inferencia.visualization_data import (
    construir_df_forecast_visualizacion,
    construir_serie_mensual_ganador,
)
from pipeline.forecast_inferencia.export_results import (
    agregar_forecast_todos_los_articulos,
    exportar_dataframe_excel,
    exportar_tablas_forecast,
)
from pipeline.forecast_inferencia.forecast_charts import guardar_graficos_forecast
from pipeline.forecast_inferencia.forecast_analysis import guardar_reporte_statsforecast_puro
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
        reentrena los tres enfoques, conserva el ganador global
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

    # Reentrenar los tres modelos y posteriormente conservar solo el ganador.
    pred, modelos, resumen = entrenar_predecir_tres_enfoques(
        df_historico_cluster,
        meses_forecast_futuro,
        config_lightgbm,
        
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
    df_segmentos_lightgbm=None,
    df_coberturas=None,
    ):
        # =================================================
        # 1. Cargar dataframe original
        # =================================================
        ##ruta_excel_matriz = "./Datos/df_matriz_ventas_articulos_forecast.xlsx"
        df = cargar_matriz_ventas(ruta_excel)
        columnas_reentrenamiento = [
            columna for columna in df if str(columna).startswith(PREFIJO_REENTRENAMIENTO)
        ]
        df_reentrenamiento = None
        if COLUMNA_MESES_TEST in df or columnas_reentrenamiento:
            validar_corte_ventas_forecast(df, meses_evaluacion)
            df_reentrenamiento = df[["codigo_articulo", *columnas_reentrenamiento]].rename(
                columns=lambda c: c.removeprefix(PREFIJO_REENTRENAMIENTO)
            )
            df = df.drop(columns=[COLUMNA_MESES_TEST, *columnas_reentrenamiento])
        elif Path(ruta_excel).resolve() == Path(cfg.INPUT_ARCHIVO_EXCEL).resolve():
            raise ValueError("Falta la serie de forecast con corte temporal en P04. Regenera los pipelines 01 a 04.")
        if df_coberturas is not None:
            clave = "codigo_articulo"
            coberturas = df_coberturas[[clave, COLUMNA_COBERTURA]].copy()
            coberturas[clave] = coberturas[clave].astype("string").str.strip()
            cobertura_por_articulo = coberturas.set_index(clave, verify_integrity=True)[COLUMNA_COBERTURA]
            df[COLUMNA_COBERTURA] = df[clave].astype("string").str.strip().map(cobertura_por_articulo)
            if df[COLUMNA_COBERTURA].isna().any():
                raise ValueError("Hay artículos de P04 sin cobertura en P02. Verifica que ambos Excel estén actualizados.")
            mascara_meses_cobertura(df[COLUMNA_COBERTURA], meses_forecast_futuro)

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

        meses_diferencia_notas = None
        if COLUMNA_MESES_DIFERENCIA_NOTA in df:
            meses_diferencia_notas = df.set_index("codigo_articulo")[COLUMNA_MESES_DIFERENCIA_NOTA]
            df = df.drop(columns=COLUMNA_MESES_DIFERENCIA_NOTA)
        (df_historico, df_metadata_articulos, metadata_por_articulo, mapa_fechas, columnas_venta) = preparar_formato_forecast_y_metadata(
            df_ventas=df.drop(columns=COLUMNA_DIFERENCIA_NOTA, errors="ignore"),
            columna_codigo="codigo_articulo",
        )

        df_historico_futuro = df_historico
        if df_reentrenamiento is not None:
            if set(df_reentrenamiento.columns) != {"codigo_articulo", *columnas_venta}:
                raise ValueError("El calendario de reentrenamiento difiere del calendario de evaluación.")
            df_historico_futuro, *_ = preparar_formato_forecast_y_metadata(
                df_ventas=df_reentrenamiento, columna_codigo="codigo_articulo"
            )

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
        # 5. MÉTRICAS DE STATSFORECAST Y CANDIDATO GLOBAL LIGHTGBM
        # =================================================
        validar_cobertura_evaluacion(df_eval_long, df_test)
        df_metricas = evaluando_metricas_por_articulo_modelo(df_eval_long)
        metricas_candidatas = [df_metricas.assign(familia_modelo="StatsForecast")]
        predicciones_candidatas = [df_eval_long]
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
                df_historico_futuro, df_segmentos_lightgbm, segmento
            )
            df_train_cluster = adjuntar_segmentos(df_train, df_segmentos_lightgbm, segmento)
            
            resultados_lightgbm = ejecutar_pipeline_lightgbm(
                df_train=df_train_cluster, df_test=df_test, config=config_lightgbm
            )
            mejor_enfoque_lightgbm_test = resultados_lightgbm["mejor_enfoque_test"]

            pred_lgbm = resultados_lightgbm["df_eval_test"]
            pred_lgbm = pred_lgbm.loc[pred_lgbm["modelo"].eq(mejor_enfoque_lightgbm_test)].copy()
            pred_lgbm["y_pred"] = redondear_predicciones_evaluacion(
                pred_lgbm["y_pred"].clip(lower=0), redondeo_evaluacion
            )
            validar_cobertura_evaluacion(pred_lgbm, df_test)
            predicciones_candidatas.append(pred_lgbm)

            # Reutilizar las métricas del ganador global cuando no se aplica redondeo.
            if redondeo_evaluacion in ("ceil", "round"):
                metricas_lgbm = evaluando_metricas_por_articulo_modelo(pred_lgbm)
            else:
                metricas_lgbm = resultados_lightgbm["metricas_test"]["articulos"]
                metricas_lgbm = metricas_lgbm.loc[
                    metricas_lgbm["modelo"].eq(mejor_enfoque_lightgbm_test)
                ]
            if set(metricas_lgbm["unique_id"]) != set(df_test["unique_id"]):
                raise ValueError("Faltan métricas del candidato LightGBM para artículos de test.")
            metricas_candidatas.append(
                metricas_lgbm.loc[:, df_metricas.columns].assign(familia_modelo="LightGBM")
            )

        # =================================================
        # 6. SELECCIÓN ÚNICA Y TRAZABILIDAD
        # =================================================
        df_best_model, df_metricas_consolidadas = mejor_modelo_por_articulo(
            pd.concat(metricas_candidatas, ignore_index=True), devolver_ranking=True
        )
        df_best_model = df_best_model.rename(columns={"familia_modelo": "familia"})
        df_best_model["error_operativo_test"] = df_best_model[COLUMNA_BIAS_ABSOLUTO]

        # La referencia estadística se lee del mismo ranking para gráficos y forecast base.
        stats = df_metricas_consolidadas.loc[df_metricas_consolidadas["familia_modelo"].eq("StatsForecast")]
        df_best_stats = (
            stats.drop_duplicates("unique_id")[df_metricas.columns]
            .rename(columns={"modelo": "best_model"}).reset_index(drop=True)
        )
        if resultados_lightgbm is not None:
            candidatos_lgbm = df_metricas_consolidadas.loc[
                df_metricas_consolidadas["familia_modelo"].eq("LightGBM")
            ]
            df_comparacion_modelos = comparar_statsforecast_lightgbm(
                df_best_stats, candidatos_lgbm, df_best_model
            )
            if segmento in metricas_lgbm.columns and segmento not in df_best_model.columns:
                asignaciones = metricas_lgbm.set_index("unique_id")[segmento]
                df_best_model[segmento] = df_best_model["unique_id"].map(asignaciones).where(
                    df_best_model["familia"].eq("LightGBM")
                )
            df_best_model = df_best_model.drop(columns="WAPE_ranking")

        # =================================================
        # 7. GENERAR FORECAST FUTURO POR FAMILIA
        # =================================================
        # INPUT: df_inferencia -> unique_id | ds | y (todo el histórico);
        #        df_best_stats -> unique_id | best_model (para rutina StatsForecast);
        #        df_best_model -> unique_id | familia | best_model (selección final).

        # PROCESO: construye futuro StatsForecast y reemplaza las filas de los SKU
        #          LightGBM con las predicciones del ganador global de test.

        # OUTPUT: df_forecast_visual -> unique_id | ds | y_pred | periodo | ...;
        #         info_visual -> metadatos de visualización;
        #         modelos_lightgbm_futuro/resumen_lightgbm_futuro -> objetos o None.
        df_forecast_visual, info_visual = construir_df_forecast_visualizacion(
            df_inferencia=df_historico,
            df_historico_futuro=df_historico_futuro,
            df_best_model=df_best_stats[["unique_id", "best_model"]],
            meses_evaluacion=meses_evaluacion,
            meses_forecast_futuro=meses_forecast_futuro,
            freq="ME", redondeo=redondeo_operativo, ventana_dummy=ventana_dummy,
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
        #        df_forecast_visual -> unique_id | ds |
        #        y_pred | periodo.
        # PROCESO: incorpora ganadores a la matriz y convierte el forecast futuro a ancho.
        # OUTPUT: df_base_resultado -> matriz original + familia/ganador/WAPE;
        #         df_resultado_final -> matriz con columnas de forecast futuro;
        #         df_forecast_wide -> forecast por artículo en formato ancho;
        #         columnas_forecast -> list[str] con nombres de columnas futuras.
        df_base_resultado = df.merge(
            df_best_model[["unique_id", "familia", "best_model"]].rename(columns={"unique_id": "codigo_articulo"}),
            on="codigo_articulo", how="left", validate="one_to_one",
        )
        df_resultado_final, df_forecast_wide, columnas_forecast, df_forecast_completo = agregar_forecast_todos_los_articulos(
            df=df_base_resultado, df_forecast=df_forecast_visual,
            columna_codigo_df="codigo_articulo", columna_id_forecast="unique_id",
            columna_fecha="ds", columna_prediccion="y_pred",
            columna_periodo="periodo", valor_periodo_forecast="Forecast futuro",
            redondeo=redondeo_operativo,
            devolver_forecast_completo=True,
        )
        if generar_reportes:
            df_serie_mensual_ganador = construir_serie_mensual_ganador(
                df_train, df_test, pd.concat(predicciones_candidatas, ignore_index=True),
                df_best_model, df_forecast_wide, columnas_forecast,
                meses_diferencia_notas=meses_diferencia_notas,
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
            "df_metricas_consolidadas": df_metricas_consolidadas,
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
            "df_forecast_completo": df_forecast_completo,
            "df_resultado_final": df_resultado_final,
            "columnas_modelos_evaluar": columnas_modelos_evaluar,
            "columnas_forecast": columnas_forecast,
            "mapa_fechas": mapa_fechas,
            "columnas_venta": columnas_venta,
            "info_split": info_split,
            "info_visual": info_visual,
            "ruta_archivo_exportado": ruta_archivo_exportado,
            #"df_dummy_por_categoria_wape": resumir_dummy_por_categoria_wape(df_best_model),
        }
        if generar_reportes:
            resultados["df_serie_mensual_ganador"] = df_serie_mensual_ganador
            exportar_tablas_forecast(resultados)
            guardar_reporte_statsforecast_puro(df_best_stats)
            guardar_graficos_forecast(resultados)
        return resultados




