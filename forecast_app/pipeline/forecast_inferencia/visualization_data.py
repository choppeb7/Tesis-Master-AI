# ============================================================
# Construir dataframe consolidado para graficar:
# entrenamiento + validación + forecast futuro
# ============================================================
import pandas as pd
import numpy as np
from pipeline.forecast_eda.ventas_forecast import COLUMNA_DIFERENCIA_NOTA
from pipeline.forecast_inferencia.forecast import predecir_best_model_por_articulo
from .evaluation_dataset import validar_cobertura_evaluacion
from .forecast_config import MESES_EVALUACION, VENTANA_DUMMY
from .train_test_split import separar_train_test_df_inferencia

def construir_df_forecast_visualizacion(
    df_inferencia,
    df_best_model,
    meses_evaluacion=MESES_EVALUACION,
    meses_forecast_futuro=6,
    freq="ME",
    redondeo=None,
    ventana_dummy=VENTANA_DUMMY,
    df_historico_futuro=None,
):
    """
    Construye un dataframe final para graficar la serie real,
    la predicción en validación y el forecast futuro.

    Requiere:
    - df_inferencia: columnas ["unique_id", "ds", "y"]
    - df_best_model: columnas ["unique_id", "best_model"]

    Retorna:
    - df_forecast_visual
    - info_split
    """

    df_temp = df_inferencia.copy()

    # ------------------------------------------------------------
    # Validaciones básicas
    # ------------------------------------------------------------

    columnas_requeridas = {"unique_id", "ds", "y"}
    faltantes = columnas_requeridas - set(df_temp.columns)

    if faltantes:
        raise ValueError(f"Faltan columnas requeridas en df_inferencia: {faltantes}")

    df_temp["ds"] = pd.to_datetime(df_temp["ds"])
    df_temp["y"] = pd.to_numeric(df_temp["y"], errors="coerce").fillna(0)

    df_temp = df_temp.sort_values(["ds", "unique_id"]).reset_index(drop=True)

    df_best_model = (
        df_best_model[["unique_id", "best_model"]]
        .drop_duplicates(subset=["unique_id"])
        .copy()
    )

    # ------------------------------------------------------------
    # Definir fechas de train y validación
    # ------------------------------------------------------------

    df_train, df_validacion_real, info_split = separar_train_test_df_inferencia(
        df_temp, meses_evaluacion=meses_evaluacion
    )
    fecha_inicio_train = info_split["fecha_inicio_train"]
    fecha_fin_train = info_split["fecha_fin_train"]
    fecha_inicio_validacion = info_split["fecha_inicio_test"]
    fecha_fin_validacion = info_split["fecha_fin_test"]

    # ------------------------------------------------------------
    # Predicción sobre validación
    # ------------------------------------------------------------
    # Aquí entrenamos únicamente con df_train y predecimos los meses
    # de validación para poder comparar y_real vs y_pred.
    # ------------------------------------------------------------

    df_pred_validacion = predecir_best_model_por_articulo(
        df_train=df_train[["unique_id", "ds", "y"]],
        df_best_model=df_best_model,
        h=meses_evaluacion,
        freq=freq,
        redondeo=redondeo,
        ventana_dummy=ventana_dummy,
    )

    df_pred_validacion = df_pred_validacion.merge(
        df_validacion_real[["unique_id", "ds", "y"]],
        on=["unique_id", "ds"],
        how="left",
        validate="one_to_one"
    )

    df_pred_validacion = df_pred_validacion.rename(
        columns={"y": "y_real"}
    )

    df_pred_validacion["periodo"] = "Validación"

    # ------------------------------------------------------------
    # Forecast futuro
    # ------------------------------------------------------------
    # Aquí usamos todo el historial real disponible para proyectar
    # los próximos meses futuros.
    # ------------------------------------------------------------

    historico_futuro = df_temp if df_historico_futuro is None else df_historico_futuro
    df_pred_futuro = predecir_best_model_por_articulo(
        df_train=historico_futuro[["unique_id", "ds", "y"]],
        df_best_model=df_best_model,
        h=meses_forecast_futuro,
        freq=freq,
        redondeo=redondeo,
        ventana_dummy=ventana_dummy,
    )

    df_pred_futuro["y_real"] = np.nan
    df_pred_futuro["periodo"] = "Forecast futuro"

    # ------------------------------------------------------------
    # Dataset de entrenamiento para graficar
    # ------------------------------------------------------------

    df_train_plot = df_train.merge(
        df_best_model,
        on="unique_id",
        how="left",
        validate="many_to_one"
    )

    df_train_plot = df_train_plot.rename(
        columns={"y": "y_real"}
    )

    df_train_plot["y_pred"] = np.nan
    df_train_plot["periodo"] = "Entrenamiento"

    # ------------------------------------------------------------
    # Ordenar columnas comunes
    # ------------------------------------------------------------

    columnas_finales = [
        "unique_id",
        "ds",
        "periodo",
        "best_model",
        "y_real",
        "y_pred"
    ]

    df_train_plot = df_train_plot[columnas_finales]
    df_pred_validacion = df_pred_validacion[columnas_finales]
    df_pred_futuro = df_pred_futuro[columnas_finales]

    # ------------------------------------------------------------
    # Consolidar todo
    # ------------------------------------------------------------

    df_forecast_visual = pd.concat(
        [
            df_train_plot,
            df_pred_validacion,
            df_pred_futuro
        ],
        ignore_index=True
    )

    df_forecast_visual = df_forecast_visual.sort_values(
        ["unique_id", "ds"]
    ).reset_index(drop=True)

    # ------------------------------------------------------------
    # Información del split
    # ------------------------------------------------------------

    info_split = {
        "fecha_inicio_train": fecha_inicio_train,
        "fecha_fin_train": fecha_fin_train,
        "fecha_inicio_validacion": fecha_inicio_validacion,
        "fecha_fin_validacion": fecha_fin_validacion,
        "fecha_inicio_forecast": df_pred_futuro["ds"].min(),
        "fecha_fin_forecast": df_pred_futuro["ds"].max(),
        "meses_train": info_split["meses_train"],
        "meses_validacion": info_split["meses_test"],
        "meses_forecast_futuro": meses_forecast_futuro,
        "cantidad_articulos": df_temp["unique_id"].nunique()
    }

    return df_forecast_visual, info_split


def construir_serie_mensual_ganador(
    df_train, df_test, predicciones_test, df_best_model, df_forecast_wide, columnas_forecast,
    meses_diferencia_notas=None,
):
    """Consolida los reales y los pronósticos del modelo seleccionado por artículo."""
    ganadores = df_best_model[["unique_id", "best_model", "familia"]]
    test = predicciones_test[["unique_id", "ds", "modelo", "y", "y_pred"]].merge(
        ganadores[["unique_id", "best_model"]],
        left_on=["unique_id", "modelo"],
        right_on=["unique_id", "best_model"],
        validate="many_to_one",
    )
    # Los ganadores forman una sola serie de evaluación aunque varíen por artículo.
    validar_cobertura_evaluacion(test.assign(modelo="seleccionado"), df_test)

    train = df_train[["unique_id", "ds", "y"]].rename(columns={"y": "y_real"})
    test = test[["unique_id", "ds", "y", "y_pred"]].rename(columns={"y": "y_real"})
    futuro = df_forecast_wide.melt(
        id_vars="unique_id", value_vars=columnas_forecast, var_name="ds", value_name="y_pred"
    )
    futuro["ds"] = pd.to_datetime(
        futuro["ds"].str.removeprefix("forecast_"), format="%Y_%m"
    ) + pd.offsets.MonthEnd(0)

    serie = pd.concat([
        train.assign(periodo="Entrenamiento"),
        test.assign(periodo="Test"),
        futuro.assign(periodo="Forecast futuro"),
    ], ignore_index=True)
    if serie.duplicated(["unique_id", "ds"]).any():
        raise ValueError("La serie mensual tiene claves artículo y mes duplicadas.")
    serie = serie.merge(ganadores, on="unique_id", how="left", validate="many_to_one")
    columnas = ["unique_id", "ds", "periodo", "y_real", "y_pred", "best_model", "familia"]
    if meses_diferencia_notas is not None:
        meses = meses_diferencia_notas.astype("string").dropna().str.split("|", regex=False).explode()
        detalle = meses[meses.ne("")].rename_axis("unique_id").reset_index(name="ds")
        detalle["ds"] = pd.to_datetime(detalle["ds"], format="%Y-%m") + pd.offsets.MonthEnd()
        detalle[COLUMNA_DIFERENCIA_NOTA] = True
        serie = serie.merge(detalle, on=["unique_id", "ds"], how="left", validate="one_to_one")
        serie[COLUMNA_DIFERENCIA_NOTA] = serie[COLUMNA_DIFERENCIA_NOTA].eq(True)
        columnas.append(COLUMNA_DIFERENCIA_NOTA)
    return serie[columnas].sort_values(["unique_id", "ds"]).reset_index(drop=True)
