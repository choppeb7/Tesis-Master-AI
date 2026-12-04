"""Validación temporal de los enfoques LightGBM A, B y C.

Este módulo NO calcula WAPE ni selecciona ganadores. Su resultado es un
DataFrame con predicciones y ventas reales, listo para el módulo evaluation.py.
"""

import pandas as pd

from .models import entrenar_predecir_tres_enfoques
from . import config as cfg

def crear_cortes_validacion(df_train, config):
    """Crear ventanas expansivas usando solo los meses de df_train.

    Ejemplo con 18 meses, horizonte 6 y 1 ventana:
    entrenar meses 1–12 y validar meses 13–18.
    """
    fechas = sorted(pd.to_datetime(df_train["ds"].unique()))
    horizonte = config.horizonte_validacion
    n_ventanas = config.ventanas_validacion

    if horizonte < 1 or n_ventanas < 1:
        raise ValueError("El horizonte y las ventanas deben ser positivos.")

    meses_iniciales = len(fechas) - horizonte * n_ventanas
    if meses_iniciales <= max(config.lags):
        raise ValueError("Histórico insuficiente para crear las ventanas de validación.")

    cortes = []
    for numero in range(n_ventanas):
        # El entrenamiento crece una ventana en cada iteración.
        fin_train = meses_iniciales + numero * horizonte

        cortes.append({
            "ventana": numero + 1,
            "corte_train": fechas[fin_train - 1],
            "inicio_validacion": fechas[fin_train],
            "fin_validacion": fechas[fin_train + horizonte - 1],
            "meses_entrenamiento": fin_train,
        })

    return cortes


def ejecutar_validacion_temporal(df_train, cortes_validacion, config, verbose=False):
    """Entrenar A/B/C en cada corte y unir predicciones con ventas observadas.

    df_train debe contener: unique_id, ds, y y segmento_cluster.
    Devuelve columnas como: unique_id, ds, y_pred, modelo,
    segmento_cluster, metodo_cluster, y, ventana.
    """
    resultados = []

    if not cortes_validacion:
        raise ValueError("No se recibieron ventanas de validación.")

    for ventana in cortes_validacion:
        # 1. Usar solo ventas anteriores al periodo que se quiere pronosticar.
        historico = df_train.loc[
            df_train["ds"] <= ventana["corte_train"]
        ].copy()

        # 2. Guardar las ventas reales de ese periodo para evaluar después.
        reales = df_train.loc[
            df_train["ds"].between(
                ventana["inicio_validacion"], ventana["fin_validacion"]
            ),
            ["unique_id", "ds", "y"],
        ].copy()

        # 3. Entrenar A/B/C desde el mismo corte y generar sus pronósticos.
        pred, _, _ = entrenar_predecir_tres_enfoques(
            df_hist=historico,
            horizonte=config.horizonte_validacion,
            config=config,
        )

        # 4. Verificar que haya una sola venta real por artículo y mes.
        if reales.duplicated(["unique_id", "ds"]).any():
            raise ValueError(f"Ventas reales duplicadas en ventana {ventana['ventana']}.")

        # 5. Comprobar cobertura por modelo: mismos artículos y meses reales.
        claves_reales = pd.MultiIndex.from_frame(reales[["unique_id", "ds"]])
        for nombre, grupo in pred.groupby("modelo"):
            claves_pred = pd.MultiIndex.from_frame(grupo[["unique_id", "ds"]])

            if (
                claves_pred.has_duplicates
                or len(claves_pred) != len(claves_reales)
                or not claves_pred.difference(claves_reales).empty
                or not claves_reales.difference(claves_pred).empty
            ):
                raise ValueError(
                    f"Cobertura incorrecta de {nombre} en ventana {ventana['ventana']}."
                )

        # 6. Incorporar y (valor real) a cada predicción de A, B y C.
        evaluacion = pred.merge(
            reales,
            on=["unique_id", "ds"],
            how="left",
            validate="many_to_one",
        )
        if evaluacion["y"].isna().any():
            raise ValueError(f"Hay ventas reales faltantes en ventana {ventana['ventana']}.")

        # 7. Identificar la ventana y guardar su DataFrame para consolidarlo.
        evaluacion["ventana"] = ventana["ventana"]
        resultados.append(evaluacion)

        if verbose:
            print(
                f"Ventana {ventana['ventana']}: "
                f"train hasta {ventana['corte_train']:%Y-%m-%d}; "
                f"validación {ventana['inicio_validacion']:%Y-%m-%d} "
                f"a {ventana['fin_validacion']:%Y-%m-%d}; "
                f"{len(evaluacion)} predicciones evaluadas."
            )

    # 8. Unir las ventanas en una sola tabla lista para calcular métricas.
    return pd.concat(resultados, ignore_index=True)
