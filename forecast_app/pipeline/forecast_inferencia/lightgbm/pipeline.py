"""Entrenamiento y evaluación A/B/C sobre el corte temporal del Pipeline 05."""

import pandas as pd

from .evaluation import (
    comparar_enfoques,
    evaluar_enfoques,
    seleccionar_mejor_enfoque,
    seleccionar_mejor_modelo_por_articulo_lightgbm,
    resumir_ganadores_por_articulo,
)
from .models import entrenar_predecir_tres_enfoques
from .reporting_resultados import generar_reportes_lightgbm


def ejecutar_pipeline_lightgbm(df_train, df_test, config):
    """Ajusta A/B/C con todo el train y selecciona un enfoque global en test."""
    pred_test, modelos_test, resumen_entrenamiento_test = entrenar_predecir_tres_enfoques(
        df_train, config.horizonte_test, config
    )

    # Unir cada pronóstico con el real del mismo artículo y mes del test.
    reales_test = df_test[["unique_id", "ds", "y"]].copy()
    reales_test["ds"] = pd.to_datetime(reales_test["ds"])
    if reales_test.duplicated(["unique_id", "ds"]).any():
        raise ValueError("Existen claves duplicadas en df_test.")

    df_eval_test = pred_test.merge(
        reales_test, on=["unique_id", "ds"], how="left", validate="many_to_one"
    )
    if df_eval_test["y"].isna().any():
        raise ValueError("Existen predicciones sin demanda real en test.")

    # El ranking global elige el candidato que competirá contra StatsForecast.
    metricas_test = evaluar_enfoques(df_eval_test, columna_segmento=config.columna_segmento)
    metricas_globales = metricas_test["global"]
    mejor_enfoque_test = seleccionar_mejor_enfoque(metricas_globales)
    comparacion_test = comparar_enfoques(metricas_globales)

    # Los ganadores por artículo y clúster son diagnósticos de la misma ventana.
    ganadores_articulo = seleccionar_mejor_modelo_por_articulo_lightgbm(metricas_test["articulos"])
    resumen_ganadores = resumir_ganadores_por_articulo(ganadores_articulo)
    reportes_test = generar_reportes_lightgbm(
        metricas=metricas_test,
        df_ganadores_articulo=ganadores_articulo,
        df_resumen_ganadores=resumen_ganadores,
        config=config,
        prefijo="lightgbm_test",
    )

    return {
        "pred_test": pred_test,
        "modelos_test": modelos_test,
        "resumen_entrenamiento_test": resumen_entrenamiento_test,
        "df_eval_test": df_eval_test,
        "metricas_test": metricas_test,
        "mejor_enfoque_test": mejor_enfoque_test,
        "comparacion_test": comparacion_test,
        "df_ganadores_articulo_test": ganadores_articulo,
        "df_resumen_ganadores_test": resumen_ganadores,
        "reportes_test": reportes_test,
        "df_resumen_ganadores_cluster_test": reportes_test["df_resumen_ganadores_cluster"],
        "reporte_global_test": {
            "tabla": reportes_test["tablas"]["global"],
            "figura": reportes_test["figuras"]["global"],
        },
        "graficos_test": reportes_test["figuras"],
    }
