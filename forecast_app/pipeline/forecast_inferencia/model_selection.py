import pandas as pd



def mejor_modelo_por_articulo(df_metricas):
    """
    Selecciona el mejor modelo StatsForecast para cada artículo.

    Prioridad:
    1. Menor error acumulado absoluto del horizonte.
    2. Menor WAPE_ranking.
    3. Menor RMSE.
    4. Menor MAE.
    """

    # 1. Ordenar las métricas por artículo y rendimiento.
    df_ordenado = df_metricas.sort_values(
        by=[
            "unique_id",
            "bias_total_abs_periodo_evaluacion",
            "WAPE_ranking",
            "RMSE",
            "MAE",
            "modelo"
        ],
        ascending=True
    )

    # 2. Seleccionar la primera fila de cada artículo.
    # La primera fila será el modelo con mejor rendimiento
    # según el orden de prioridades definido.
    df_mejor_modelo = (
        df_ordenado
        .groupby("unique_id", as_index=False)
        .first()
    )

    # 3. Renombrar la columna del modelo seleccionado.
    df_mejor_modelo = df_mejor_modelo.rename(
        columns={"modelo": "best_model"}
    )

    # 4. Devolver el resultado.
    return df_mejor_modelo
