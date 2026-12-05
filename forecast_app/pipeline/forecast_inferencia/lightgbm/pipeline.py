
import pandas as pd

# =====================================================
# IMPORTACIONES DE LOS MÓDULOS LIGHTGBM
# =====================================================

from .models import entrenar_predecir_tres_enfoques
from .reporting_resultados import generar_reportes_lightgbm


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
    resumir_ganadores_por_cluster
)

from .charts import (
    guardar_reporte_global_lightgbm,
    guardar_pastel_ganadores,
    guardar_barras_ganadores,
    guardar_heatmap_metricas_cluster,
    guardar_barras_errores_globales,
    guardar_radiografia_boxplots_lightgbm,
    guardar_barras_apiladas_ganadores_por_cluster
)


# =====================================================
# ORQUESTADOR PRINCIPAL LIGHTGBM
# =====================================================

def ejecutar_pipeline_lightgbm(df_train, df_test, config):
    """
    Ejecuta las tres metodologías LightGBM (A, B y C).

    INPUT:
        df_train: DataFrame de entrenamiento (18 meses).
            unique_id | ds | y | segmento_cluster | ...
        df_test: DataFrame de test independiente (6 meses).
            unique_id | ds | y
        config: LightGBMConfig con parámetros y columna_segmento.

    OUTPUT:
        dict: resultados, métricas, ganadores, modelos y
              reportes de validación y test.
    """

    # =================================================
    # 1. CREAR VENTANAS DE VALIDACIÓN TEMPORAL
    # =================================================
    # INPUT:  df_train + config (horizonte y ventanas).
    # OUTPUT: cortes -> lista de fechas de corte y validación.
    
    cortes = crear_cortes_validacion(df_train, config)

    # =================================================
    # 2. EJECUTAR VALIDACIÓN TEMPORAL DE A/B/C
    # =================================================
    # INPUT:  df_train + cortes + config.
    # OUTPUT: df_eval_validacion -> DataFrame mensual:
    #         unique_id | ds | modelo | y | y_pred |
    #         ventana | segmento_cluster
    
    df_eval_validacion = ejecutar_validacion_temporal(
        df_train,
        cortes,
        config
    )

    # =================================================
    # 3. CALCULAR MÉTRICAS DE VALIDACIÓN
    # =================================================
    # INPUT:  df_eval_validacion (predicciones y valores reales).
    # OUTPUT: metricas_validacion -> dict de DataFrames:
    #   "global":    modelo | error_horizonte_total |
    #                error_horizonte_pct | error_absoluto_total | WAPE | RMSE
    #   "articulos": unique_id | modelo | ventana | y_real | y_pred |
    #                bias_total_abs_periodo_evaluacion |
    #                error_horizonte_pct | WAPE | RMSE | ...
    #   "segmentos": segmento_cluster | modelo |
    #                error_horizonte_total | error_horizonte_pct | WAPE | ...
    
    metricas_validacion = evaluar_enfoques(
        df_eval_validacion,
        columna_segmento=config.columna_segmento
    )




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
    # 5. SELECCIONAR GANADORES POR ARTÍCULO (VALIDACIÓN)
    # =================================================
    # INPUT:  metricas_validacion["articulos"]:
    #         unique_id | modelo | ventana | métricas...
    # OUTPUT: df_ganadores_articulo:
    #         unique_id | best_model | métricas... (una fila por SKU).
    #         Varias ventanas se consolidan sin cancelar sus errores.

    df_ganadores_articulo_validacion = seleccionar_mejor_modelo_por_articulo_lightgbm(
        metricas_validacion["articulos"]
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
    
    df_resumen_ganadores_validacion = resumir_ganadores_por_articulo(
        df_ganadores_articulo_validacion
    )

    # =================================================
    # 7. REENTRENAR A/B/C Y PRONOSTICAR TEST
    # =================================================
    # INPUT:  df_train completo + config.horizonte_test + config.
    # OUTPUT: pred_test -> unique_id | ds | modelo | y_pred |
    #                      segmento_cluster
    #         modelos_test -> modelos entrenados.
    #         resumen_entrenamiento_test -> resumen del ajuste.
    pred_test, modelos_test, resumen_entrenamiento_test = (
        entrenar_predecir_tres_enfoques(
            df_train,
            config.horizonte_test,
            config
        )
    )


    # =================================================
    # 8. UNIR PRONÓSTICOS CON LA DEMANDA REAL DE TEST
    # =================================================
    # INPUT:  pred_test -> unique_id | ds | modelo | y_pred | ...
    #         df_test   -> unique_id | ds | y
    # OUTPUT: df_eval_test -> unique_id | ds | modelo | y_pred |
    #         y | segmento_cluster (una fila por SKU/mes/modelo).
    reales_test = df_test[["unique_id", "ds", "y"]].copy()
    pred_test = pred_test.copy()

    reales_test["ds"] = pd.to_datetime(reales_test["ds"])
    pred_test["ds"] = pd.to_datetime(pred_test["ds"])

    if reales_test.duplicated(["unique_id", "ds"]).any():
        raise ValueError("Existen claves duplicadas en df_test.")

    df_eval_test = pred_test.merge(
        reales_test,
        on=["unique_id", "ds"],
        how="left",
        validate="many_to_one"
    )

    if df_eval_test["y"].isna().any():
        raise ValueError("Existen predicciones sin demanda real en test.")

    # =================================================
    # 9. CALCULAR MÉTRICAS Y COMPARAR A/B/C EN TEST
    # =================================================
    # INPUT:  df_eval_test -> pronósticos + demanda real.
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
    # 10. SELECCIONAR GANADORES POR ARTÍCULO (TEST)
    # =================================================
    # INPUT:  metricas_test["articulos"]:
    #         unique_id | modelo | ventana (si aplica) | métricas...
    # OUTPUT: df_ganadores_articulo_test -> unique_id | best_model | ...
    #         df_resumen_ganadores_test -> best_model | articulos | pct
    #         SOLO diagnóstico retrospectivo; no selección de modelos.
    df_ganadores_articulo_test = seleccionar_mejor_modelo_por_articulo_lightgbm(
        metricas_test["articulos"]
    )

    df_resumen_ganadores_test = resumir_ganadores_por_articulo(
        df_ganadores_articulo_test
    )

    # =================================================
    # 11. GENERAR REPORTES DE VALIDACIÓN Y TEST
    # =================================================
    # INPUT:  metricas_*, ganadores_*, config, prefijo.
    # OUTPUT: reportes_* -> dict con "tablas", "figuras" y
    #         "df_resumen_ganadores_cluster" (según reporting_resultados.py).
    #         Los prefijos impiden sobrescribir archivos.
    reportes_validacion = generar_reportes_lightgbm(
        metricas=metricas_validacion,
        df_ganadores_articulo=df_ganadores_articulo_validacion,
        df_resumen_ganadores=df_resumen_ganadores_validacion,
        config=config,
        prefijo="lightgbm_validacion"
    )

    reportes_test = generar_reportes_lightgbm(
        metricas=metricas_test,
        df_ganadores_articulo=df_ganadores_articulo_test,
        df_resumen_ganadores=df_resumen_ganadores_test,
        config=config,
        prefijo="lightgbm_test"
    )

    # =================================================
    # 12. DEVOLVER RESULTADOS DEL PIPELINE
    # =================================================
    # OUTPUT: dict con métricas, comparaciones, ganadores,
    #         predicciones, modelos y reportes de ambos conjuntos.
    return {
        # Validación
        "cortes_validacion": cortes,
        "df_eval_validacion": df_eval_validacion,
        "metricas_validacion": metricas_validacion,
        "comparacion_validacion": comparacion_validacion,
        "mejor_enfoque": mejor_enfoque,
        "df_ganadores_articulo": df_ganadores_articulo_validacion,
        "df_resumen_ganadores": df_resumen_ganadores_validacion,

        # Test independiente (análisis descriptivo de ganadores)
        "pred_test": pred_test,
        "modelos_test": modelos_test,
        "resumen_entrenamiento_test": resumen_entrenamiento_test,
        "df_eval_test": df_eval_test,
        "metricas_test": metricas_test,
        "comparacion_test": comparacion_test,
        "df_ganadores_articulo_test": df_ganadores_articulo_test,
        "df_resumen_ganadores_test": df_resumen_ganadores_test,

        # Reportes de validación y test
        "reportes_validacion": reportes_validacion,
        "reportes_test": reportes_test,
        "df_resumen_ganadores_cluster": reportes_validacion[
            "df_resumen_ganadores_cluster"
        ],
        "df_resumen_ganadores_cluster_test": reportes_test[
            "df_resumen_ganadores_cluster"
        ],

        # Compatibilidad con las claves anteriores del pipeline
        "reporte_global_validacion": {
            "tabla": reportes_validacion["tablas"]["global"],
            "figura": reportes_validacion["figuras"]["global"],
        },
        "reporte_global_test": {
            "tabla": reportes_test["tablas"]["global"],
            "figura": reportes_test["figuras"]["global"],
        },
        "graficos_validacion": reportes_validacion["figuras"],
        "graficos_test": reportes_test["figuras"],
    }

   