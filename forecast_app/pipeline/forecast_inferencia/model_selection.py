import numpy as np
import pandas as pd


COLUMNA_BIAS_ABSOLUTO = "bias_total_abs_periodo_evaluacion"
METRICAS_SELECCION = [COLUMNA_BIAS_ABSOLUTO, "WAPE_ranking", "RMSE", "MAE"]


def mejor_modelo_por_articulo(df_metricas, *, devolver_ranking=False):
    """Selecciona una fila por artículo a partir de las métricas del mismo test."""
    claves = ["unique_id", "modelo"]
    faltantes = set(claves + METRICAS_SELECCION) - set(df_metricas.columns)
    if faltantes:
        raise ValueError(f"Faltan columnas para seleccionar el modelo: {sorted(faltantes)}.")
    if df_metricas.empty or df_metricas[claves].isna().any().any():
        raise ValueError("Se requieren métricas con artículo y modelo informados.")
    if df_metricas.duplicated(claves).any():
        raise ValueError("Hay métricas duplicadas por artículo y modelo.")

    ranking = df_metricas.copy()
    ranking[METRICAS_SELECCION] = ranking[METRICAS_SELECCION].apply(pd.to_numeric)
    metricas_finitas = ranking[[COLUMNA_BIAS_ABSOLUTO, "RMSE", "MAE"]]
    if not np.isfinite(metricas_finitas.to_numpy(dtype=float)).all() or (metricas_finitas < 0).any().any():
        raise ValueError("El bias absoluto, RMSE y MAE deben ser finitos y no negativos.")
    wape_ranking = ranking["WAPE_ranking"]
    if wape_ranking.isna().any() or wape_ranking.lt(0).any():
        raise ValueError("WAPE_ranking debe ser no negativo, incluido +inf para sobrepronóstico sin demanda.")

    ranking = ranking.sort_values(["unique_id", *METRICAS_SELECCION, "modelo"], ignore_index=True)
    seleccionados = ~ranking["unique_id"].duplicated()
    ganadores = ranking.loc[seleccionados].rename(columns={"modelo": "best_model"}).reset_index(drop=True)

    if not devolver_ranking:
        return ganadores

    bias_por_articulo = ranking.groupby("unique_id", sort=False)[COLUMNA_BIAS_ABSOLUTO]
    # Los empates de bias comparten posición. El ganador aplica todos los desempates.
    ranking["ranking_bias"] = bias_por_articulo.rank(method="min").astype(int)
    ranking["es_modelo_seleccionado"] = seleccionados
    ranking["diferencia_vs_minimo_bias"] = ranking[COLUMNA_BIAS_ABSOLUTO] - bias_por_articulo.transform("min")
    return ganadores, ranking
