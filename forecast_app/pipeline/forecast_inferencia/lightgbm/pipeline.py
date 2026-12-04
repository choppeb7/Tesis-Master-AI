
import pandas as pd

# =====================================================
# IMPORTACIONES DE LOS MÓDULOS LIGHTGBM
# =====================================================

from .models import entrenar_predecir_tres_enfoques

from .validation import (
    crear_cortes_validacion,
    ejecutar_validacion_temporal,
)

from .evaluation import (
    evaluar_enfoques,
    comparar_enfoques,
    seleccionar_mejor_enfoque,
    seleccionar_mejor_modelo_por_articulo_lightgbm,
    resumir_ganadores_por_articulo,
)

from .charts import (
    guardar_reporte_global_lightgbm,
    guardar_pastel_ganadores,
    guardar_barras_ganadores,
    guardar_heatmap_metricas_cluster,
    guardar_barras_errores_globales,
    guardar_radiografia_boxplots_lightgbm
)


# =====================================================
# ORQUESTADOR PRINCIPAL LIGHTGBM
# =====================================================

def ejecutar_pipeline_lightgbm(df_train, df_test, config):
    """
    Ejecuta el experimento LightGBM A/B/C.

    INPUT:
        df_train:
            DataFrame con 18 meses históricos.
            Columnas: unique_id | ds | y
            Debe tener disponible segmento_cluster para B y C.

        df_test:
            DataFrame con 6 meses de demanda real.
            Columnas: unique_id | ds | y

        config:
            Objeto LightGBMConfig con parámetros de
            entrenamiento, validación y predicción.

    OUTPUT:
        Diccionario con resultados de validación,
        selección de modelos, gráficos y test.
    """

    # =================================================
    # 1. CREAR VENTANAS DE VALIDACIÓN TEMPORAL
    # =================================================
    # INPUT:
    #   df_train: unique_id | ds | y
    #   config: horizonte y cantidad de ventanas.
    #
    # PROCESO:
    #   Identifica las fechas de entrenamiento y validación
    #   dentro de los 18 meses disponibles.
    #   No entrena modelos ni genera predicciones.
    #
    # OUTPUT:
    #   cortes: lista de diccionarios.
    #   Ejemplo:
    #   [{ventana: 1, corte_train: fecha,
    #     inicio_validacion: fecha, fin_validacion: fecha}]

    cortes = crear_cortes_validacion(
        df_train,
        config
    )

    # =================================================
    # 2. EJECUTAR VALIDACIÓN TEMPORAL DE A/B/C
    # =================================================
    # INPUT:
    #   df_train: unique_id | ds | y
    #   cortes: lista de ventanas temporales.
    #   config: parámetros LightGBM.
    #
    # PROCESO:
    #   Para cada ventana:
    #   - Separa entrenamiento interno y validación.
    #   - Entrena los enfoques A, B y C usando models.py.
    #   - Pronostica los meses de validación.
    #   - Une predicciones con ventas reales.
    #
    # OUTPUT:
    #   df_eval_validacion: DataFrame mensual (formato largo).
    #
    #   unique_id | ds | modelo | y | y_pred |
    #   ventana | segmento_cluster
    #
    #   Una fila por artículo, mes, modelo y ventana.

    df_eval_validacion = ejecutar_validacion_temporal(
        df_train,
        cortes,
        config
    )

    # =================================================
    # 3. CALCULAR MÉTRICAS OPERATIVAS DE VALIDACIÓN
    # =================================================
    # INPUT:
    #   df_eval_validacion:
    #   unique_id | ds | modelo | y | y_pred |
    #   ventana | segmento_cluster
    #
    # PROCESO:
    #   Calcula error del horizonte, error absoluto
    #   mensual, WAPE y RMSE.
    #   Evalúa los resultados en tres niveles:
    #   - Global: rendimiento general A/B/C.
    #   - Artículo: rendimiento de cada modelo por SKU.
    #   - Segmento: rendimiento de A/B/C por cluster.
    #
    # OUTPUT:
    #   metricas_validacion: diccionario de DataFrames.
    #
    #   {
    #       "global": df_global,
    #       "articulos": df_articulos,
    #       "segmentos": df_segmentos
    #   }
    #
    #   df_global:
    #       modelo | error_horizonte_total |
    #       error_horizonte_pct | error_absoluto_total |
    #       WAPE | RMSE
    #       Una fila por modelo (A, B, C).
    #
    #   df_articulos:
    #       unique_id | modelo | ventana | y_real |
    #       y_pred | bias_total_abs_periodo_evaluacion |
    #       error_horizonte_pct | WAPE | RMSE | ...
    #       Una fila por artículo, modelo y ventana.
    #
    #   df_segmentos:
    #       segmento_cluster | modelo |
    #       error_horizonte_total | error_horizonte_pct |
    #       WAPE | RMSE | ...
    #       Una fila por cluster y modelo.

    metricas_validacion = evaluar_enfoques(
        df_eval_validacion,
        columna_segmento=config.columna_segmento
    )

    # =================================================
    # 4. COMPARAR Y SELECCIONAR GANADOR GLOBAL
    # =================================================
    # INPUT:
    #   metricas_validacion["global"]: DataFrame.
    #   Una fila por enfoque A, B y C.
    #
    # PROCESO:
    #   comparar_enfoques():
    #       Calcula diferencias de error entre A/B,
    #       B/C y A/C.
    #
    #   seleccionar_mejor_enfoque():
    #       Ordena metodologías por menor error operativo
    #       del horizonte. WAPE y RMSE desempatan.
    #
    # OUTPUT:
    #   comparacion_validacion: DataFrame.
    #       referencia | alternativa |
    #       mejora_error_horizonte | mejora_WAPE_pp | ...
    #
    #   mejor_enfoque: string.
    #       Ejemplo: "B_global_cluster"

    comparacion_validacion = comparar_enfoques(
        metricas_validacion["global"]
    )

    mejor_enfoque = seleccionar_mejor_enfoque(
        metricas_validacion["global"]
    )

    # =================================================
    # 5. SELECCIONAR GANADOR POR ARTÍCULO
    # =================================================
    # INPUT:
    #   metricas_validacion["articulos"]: DataFrame.
    #   unique_id | modelo | ventana |
    #   bias_total_abs_periodo_evaluacion |
    #   WAPE | RMSE | ...
    #
    # PROCESO:
    #   - Si existen varias ventanas, consolida los
    #     errores de cada artículo y modelo, sin
    #     compensar errores entre ventanas.
    #   - Compara A, B y C para cada artículo.
    #   - Selecciona el de menor error operativo.
    #
    # OUTPUT:
    #   df_ganadores_articulo: DataFrame.
    #   unique_id | best_model | métricas...
    #
    #   Una fila por artículo.

    df_ganadores_articulo = (
        seleccionar_mejor_modelo_por_articulo_lightgbm(
            metricas_validacion["articulos"]
        )
    )

    # =================================================
    # 6. RESUMIR DISTRIBUCIÓN DE MODELOS GANADORES
    # =================================================
    # INPUT:
    #   df_ganadores_articulo: DataFrame.
    #   unique_id | best_model | métricas...
    #
    # PROCESO:
    #   Cuenta cuántos artículos ganó cada enfoque
    #   y calcula su participación porcentual.
    #
    # OUTPUT:
    #   df_resumen_ganadores: DataFrame.
    #   best_model | articulos | pct
    #
    #   Una fila por metodología ganadora.
    #   Ejemplo:
    #   A_global                | 120 | 20.03
    #   B_global_cluster        | 260 | 43.41
    #   C_por_cluster_hibrido   | 219 | 36.56

    df_resumen_ganadores = resumir_ganadores_por_articulo(
        df_ganadores_articulo
    )

    # =================================================
    # 7. GENERAR GRÁFICOS Y REPORTES DE VALIDACIÓN
    # =================================================
    # INPUT:
    #   metricas_validacion["global"]:
    #       Una fila por modelo con métricas globales.
    #
    #   df_resumen_ganadores:
    #       best_model | articulos | pct
    #
    # PROCESO:
    #   guardar_reporte_global_lightgbm():
    #       Exporta métricas globales a Excel y genera
    #       gráfico comparativo de A/B/C.
    #
    #   guardar_graficos_ganadores_lightgbm():
    #       Genera pastel y barras de distribución
    #       utilizando los conteos ya calculados.
    #
    # OUTPUT:
    #   reporte_global_validacion: diccionario de rutas.
    #       {"tabla": Path, "figura": Path}
    #
    #   graficos_ganadores_validacion:
    #       {"pastel": Path, "barras": Path}
    #
    #   Carpetas:
    #       reports/tables/05_forecast_inferencia/lightGBM/
    #       reports/figures/05_forecast_inferencia/lightGBM/



    # =================================================
    # 8. REENTRENAR A/B/C CON TODO DF_TRAIN
    # =================================================
    # INPUT:
    #   df_train: histórico completo de entrenamiento.
    #   config.horizonte_test: normalmente 6 meses.
    #   config: parámetros de LightGBM.
    #
    # PROCESO:
    #   - Entrena A con todos los artículos.
    #   - Entrena B utilizando cluster como feature.
    #   - Entrena C mediante modelos por cluster,
    #     con respaldo A cuando sea necesario.
    #   - Genera predicciones de los meses de test.
    #
    # OUTPUT:
    #   pred_test: DataFrame mensual.
    #       unique_id | ds | modelo | y_pred |
    #       segmento_cluster
    #
    #   modelos_test:
    #       Objetos de modelos entrenados.
    #
    #   resumen_entrenamiento_test:
    #       Información del entrenamiento.

    pred_test, modelos_test, resumen_entrenamiento_test = (
        entrenar_predecir_tres_enfoques(
            df_train,
            config.horizonte_test,
            config
        )
    )

    # =================================================
    # 9. UNIR PREDICCIONES CON DEMANDA REAL DEL TEST
    # =================================================
    # INPUT:
    #   pred_test:
    #       unique_id | ds | modelo | y_pred | ...
    #
    #   df_test:
    #       unique_id | ds | y
    #
    # PROCESO:
    #   - Normaliza las fechas.
    #   - Verifica duplicados en datos reales.
    #   - Relaciona predicciones y ventas reales
    #     utilizando unique_id y ds.
    #
    # OUTPUT:
    #   df_eval_test: DataFrame mensual.
    #       unique_id | ds | modelo | y_pred | y |
    #       segmento_cluster
    #
    #   Una fila por artículo, mes y modelo.

    reales_test = df_test[
        ["unique_id", "ds", "y"]
    ].copy()

    pred_test = pred_test.copy()

    reales_test["ds"] = pd.to_datetime(reales_test["ds"])
    pred_test["ds"] = pd.to_datetime(pred_test["ds"])

    if reales_test.duplicated(["unique_id", "ds"]).any():
        raise ValueError(
            "Existen claves duplicadas en df_test."
        )

    df_eval_test = pred_test.merge(
        reales_test,
        on=["unique_id", "ds"],
        how="left",
        validate="many_to_one"
    )

    if df_eval_test["y"].isna().any():
        raise ValueError(
            "Existen predicciones sin demanda real en test."
        )

    # =================================================
    # 10. EVALUAR TEST INDEPENDIENTE
    # =================================================
    # INPUT:
    #   df_eval_test:
    #   unique_id | ds | modelo | y | y_pred |
    #   segmento_cluster
    #
    # PROCESO:
    #   Calcula las mismas métricas utilizadas en
    #   validación, pero ahora sobre los seis meses
    #   independientes del test.
    #
    #   IMPORTANTE:
    #   El ganador global ya fue seleccionado usando
    #   exclusivamente los datos de validación.
    #   No se vuelve a seleccionar utilizando test.
    #
    # OUTPUT:
    #   metricas_test: diccionario de DataFrames.
    #
    #   {
    #       "global": df_global_test,
    #       "articulos": df_articulos_test,
    #       "segmentos": df_segmentos_test
    #   }
    #
    #   comparacion_test: DataFrame.
    #   Diferencias de métricas A/B, B/C y A/C.

    metricas_test = evaluar_enfoques(
        df_eval_test,
        columna_segmento=config.columna_segmento
    )

    comparacion_test = comparar_enfoques(
        metricas_test["global"]
    )

    # =================================================
    # 11. GENERAR REPORTE GLOBAL DEL TEST
    # =================================================
    # INPUT:
    #   metricas_test["global"]: DataFrame.
    #   modelo | error_horizonte_total |
    #   error_horizonte_pct | WAPE | RMSE | ...
    #
    # PROCESO:
    #   Exporta la tabla global y su figura comparativa.
    #
    # OUTPUT:
    #   reporte_global_test:
    #       {"tabla": Path, "figura": Path}

    reporte_global_test = guardar_reporte_global_lightgbm(
        metricas_test["global"],
        prefijo="lightgbm_test"
    )


    # =================================================
    # 12. GENERAR GRÁFICOS Y REPORTES LIGHTGBM
    # =================================================
    # INPUT:
    #   metricas_validacion["global"]:
    #       modelo | error_horizonte_pct | WAPE | ...
    #
    #   metricas_validacion["segmentos"]:
    #       segmento_cluster | modelo |
    #       error_horizonte_pct | WAPE | RMSE | ...
    #
    #   df_resumen_ganadores:
    #       best_model | articulos | pct
    #
    #   metricas_test["global"]:
    #       Métricas globales de A/B/C en test.
    #
    # PROCESO:
    #   Exportar tablas y generar figuras de validación
    #   y test, sin volver a calcular métricas.
    #
    # OUTPUT:
    #   Rutas Path de todos los reportes exportados.
    # =================================================

    # 12.1. Reporte global de validación.
    reporte_global_validacion = guardar_reporte_global_lightgbm(
        df_global=metricas_validacion["global"],
        prefijo="lightgbm_validacion"
    )

    ruta_errores_globales = guardar_barras_errores_globales(
    df=metricas_validacion["global"],
    titulo="Error operativo vs. error absoluto - LightGBM",
    nombre_archivo="lightgbm_validacion_errores_globales.png"
)

    # 12.2. Pastel de modelos ganadores por artículo.
    ruta_pastel = guardar_pastel_ganadores(
        df=df_resumen_ganadores,
        nombre_archivo="lightgbm_validacion_pastel_ganadores.png",
        titulo="Distribución de modelos ganadores LightGBM"
    )

    # 12.3. Barras de modelos ganadores por artículo.
    ruta_barras = guardar_barras_ganadores(
        df=df_resumen_ganadores,
        nombre_archivo="lightgbm_validacion_barras_ganadores.png",
        titulo="Artículos ganados por metodología LightGBM"
    )

    # 12.4. Heatmap de error operativo por cluster.
    ruta_heatmap = guardar_heatmap_metricas_cluster(
        df=metricas_validacion["segmentos"],
        metrica="error_horizonte_pct",
        columna_segmento=config.columna_segmento,
        nombre_archivo="lightgbm_validacion_heatmap_cluster.png",
        titulo="Error operativo por cluster y metodología"
    )

    # 12.5. Heatmap de error operativo por cluster.
    ruta_heatmap = guardar_heatmap_metricas_cluster(
        df=metricas_validacion["segmentos"],
        metrica="WAPE",
        columna_segmento=config.columna_segmento,
        nombre_archivo="lightgbm_validacion_heatmap_cluster.png",
        titulo="WAPE por cluster y metodología lightgbm"
    )

    # 12.6. Reporte global del test independiente.
    reporte_global_test = guardar_reporte_global_lightgbm(
        df_global=metricas_test["global"],
        prefijo="lightgbm_test"
    )

    # =================================================
    # INPUT:
    #   metricas_validacion["articulos"]:
    #   unique_id | modelo | ventana |
    #   bias_total_abs_periodo_evaluacion |
    #   error_horizonte_pct | WAPE | RMSE
    #
    # PROCESO:
    #   Genera una figura 2x2.
    #   Cada subplot compara A, B y C mediante boxplots.
    #   Los errores se analizan a nivel artículo y ventana.
    #
    # OUTPUT:
    #   ruta_radiografia_boxplots: Path del PNG.
    # =================================================

    ruta_radiografia_boxplots= guardar_radiografia_boxplots_lightgbm(
    df=metricas_validacion["articulos"],
    titulo="Radiografía de errores por metodología LightGBM",
    nombre_archivo="lightgbm_validacion_radiografia_boxplots.png",
    mostrar_fliers=True
    )

    # 12.7. Consolidar rutas de figuras de validación.
    graficos_validacion = {
    "pastel_ganadores": ruta_pastel,
    "barras_ganadores": ruta_barras,
    "heatmap_cluster": ruta_heatmap,
    "errores_globales": ruta_errores_globales,
    "boxplots_articulos": ruta_radiografia_boxplots,
    } # 


    # =================================================
    # 13. DEVOLVER RESULTADOS DEL PIPELINE
    # =================================================
    # OUTPUT:
    #   Diccionario con todos los DataFrames, métricas,
    #   modelos y rutas de reportes del experimento.

    return {
        # Validación
        "cortes_validacion": cortes,
        "df_eval_validacion": df_eval_validacion,
        "metricas_validacion": metricas_validacion,
        "comparacion_validacion": comparacion_validacion,

        # Modelos ganadores
        "mejor_enfoque": mejor_enfoque,
        "df_ganadores_articulo": df_ganadores_articulo,
        "df_resumen_ganadores": df_resumen_ganadores,

        # Test independiente
        "pred_test": pred_test,
        "modelos_test": modelos_test,
        "df_eval_test": df_eval_test,
        "metricas_test": metricas_test,
        "comparacion_test": comparacion_test,

        # Reportes y figuras
        "reporte_global_validacion": reporte_global_validacion,
        "reporte_global_test": reporte_global_test,
        "graficos_validacion": graficos_validacion
    }


    # ==========================================================================================================================================

   