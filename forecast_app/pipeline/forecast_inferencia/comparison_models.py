"""Comparación retrospectiva: un LightGBM global vs. mejor StatsForecast por SKU.

No entrena modelos: compara métricas ya calculadas sobre el mismo test.
"""

import numpy as np
import pandas as pd


def comparar_statsforecast_lightgbm(
    df_best_stats, df_metricas_lightgbm_test, mejor_enfoque_lightgbm_test
):
    """Elige la familia con menor error operativo del horizonte por artículo.

    INPUT:
        df_best_stats: unique_id | best_model | WAPE |
            bias_total_abs_periodo_evaluacion | ... (una fila/SKU).
        df_metricas_lightgbm_test: unique_id | modelo | WAPE |
            bias_total_abs_periodo_evaluacion | ... (una fila/SKU/metodología).
        mejor_enfoque_lightgbm_test: str, único enfoque A/B/C ganador global.

    PROCESO:
        Filtra el LightGBM ganador, compara el error operativo en test
        y conserva las métricas de la familia ganadora (empate: StatsForecast).

    OUTPUT:
        df_comparacion: unique_id | modelo_stats | modelo_lightgbm |
            error_stats | error_lightgbm | mejora_abs | mejora_pct |
            familia_ganadora | best_model.
        df_best_model: unique_id | familia | best_model | WAPE |
            bias_total_abs_periodo_evaluacion | error_operativo_test | ...
            Una fila por artículo.
    """
    metrica = "bias_total_abs_periodo_evaluacion"

    # 1. Preparar ambos candidatos, sin cambiar el significado del WAPE.
    stats = df_best_stats.copy()
    lgbm = df_metricas_lightgbm_test[
        df_metricas_lightgbm_test["modelo"] == mejor_enfoque_lightgbm_test
    ].copy()

    for nombre, datos, columna_modelo in (
        ("StatsForecast", stats, "best_model"),
        ("LightGBM", lgbm, "modelo"),
    ):
        faltantes = {"unique_id", columna_modelo, metrica, "WAPE"} - set(datos.columns)
        if faltantes:
            raise ValueError(f"{nombre}: faltan columnas {sorted(faltantes)}")
        if datos.empty or datos["unique_id"].isna().any() or datos["unique_id"].duplicated().any():
            raise ValueError(f"{nombre}: se espera una fila por artículo, sin IDs nulos.")
        errores = pd.to_numeric(datos[metrica], errors="raise")
        if not np.isfinite(errores.to_numpy(dtype=float)).all() or (errores < 0).any():
            raise ValueError(f"{nombre}: valores inválidos de {metrica}.")

    if set(stats["unique_id"]) != set(lgbm["unique_id"]):
        raise ValueError("StatsForecast y LightGBM deben tener los mismos artículos en test.")

    stats["familia"] = "StatsForecast"
    lgbm["familia"] = "LightGBM"
    lgbm["best_model"] = lgbm["modelo"]

    # 2. Comparar el error operativo individual (NO el WAPE).
    df_comparacion = stats[["unique_id", "best_model", metrica]].rename(
        columns={"best_model": "modelo_stats", metrica: "error_stats"}
    ).merge(
        lgbm[["unique_id", "modelo", metrica]].rename(
            columns={"modelo": "modelo_lightgbm", metrica: "error_lightgbm"}
        ),
        on="unique_id", validate="one_to_one"
    )

    df_comparacion["mejora_abs"] = (
        df_comparacion["error_stats"] - df_comparacion["error_lightgbm"]
    )
    df_comparacion["mejora_pct"] = (
        100 * df_comparacion["mejora_abs"]
        / df_comparacion["error_stats"].replace(0, np.nan)
    )

    # 3. Elegir por artículo. En empate, conservar StatsForecast.
    gana_lgbm = df_comparacion["mejora_abs"] > 0
    df_comparacion["familia_ganadora"] = np.where(gana_lgbm, "LightGBM", "StatsForecast")
    df_comparacion["best_model"] = np.where(
        gana_lgbm, df_comparacion["modelo_lightgbm"], df_comparacion["modelo_stats"]
    )

    # 4. Conservar todos los datos del ganador, usando WAPE en ambas familias.
    articulos_lgbm = df_comparacion.loc[gana_lgbm, "unique_id"]
    ganadores_stats = stats[~stats["unique_id"].isin(articulos_lgbm)]
    ganadores_lgbm = lgbm[lgbm["unique_id"].isin(articulos_lgbm)]

    df_best_model = pd.concat([ganadores_stats, ganadores_lgbm], ignore_index=True)
    df_best_model["error_operativo_test"] = df_best_model[metrica]
    # WAPE_ranking es una columna auxiliar original de StatsForecast;
    # no la necesitamos para clasificación ni como salida final común.
    df_best_model = df_best_model.drop(columns=["WAPE_ranking", "modelo"], errors="ignore")
    df_best_model = df_best_model.sort_values("unique_id").reset_index(drop=True)

    return df_comparacion, df_best_model
