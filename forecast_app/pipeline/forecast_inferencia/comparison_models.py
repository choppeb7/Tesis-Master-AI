"""Diagnóstico retrospectivo entre los candidatos de las dos familias."""

import pandas as pd

from .model_selection import COLUMNA_BIAS_ABSOLUTO


def comparar_statsforecast_lightgbm(df_best_stats, df_candidato_lightgbm, df_best_model):
    """Compara errores pareados y adjunta el ganador decidido por el selector central."""
    stats = df_best_stats[["unique_id", "best_model", COLUMNA_BIAS_ABSOLUTO]].rename(
        columns={"best_model": "modelo_stats", COLUMNA_BIAS_ABSOLUTO: "error_stats"}
    )
    lightgbm = df_candidato_lightgbm[["unique_id", "modelo", COLUMNA_BIAS_ABSOLUTO]].rename(
        columns={"modelo": "modelo_lightgbm", COLUMNA_BIAS_ABSOLUTO: "error_lightgbm"}
    )

    comparacion = stats.merge(lightgbm, on="unique_id", validate="one_to_one")
    comparacion["mejora_abs"] = comparacion["error_stats"] - comparacion["error_lightgbm"]
    comparacion["mejora_pct"] = (
        100 * comparacion["mejora_abs"] / comparacion["error_stats"].where(comparacion["error_stats"].ne(0))
    )

    seleccion = df_best_model[["unique_id", "familia", "best_model"]].rename(
        columns={"familia": "familia_ganadora"}
    )
    return comparacion.merge(seleccion, on="unique_id", validate="one_to_one")
