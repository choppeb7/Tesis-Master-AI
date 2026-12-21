"""Entrenamiento y predicción LightGBM A/B/C para el Pipeline 05.

Entrada: df_hist con unique_id, ds, y y segmento_cluster.
Salida: predicciones, modelos entrenados y resumen por segmento.
No prepara datos, no calcula métricas ni exporta archivos.
"""

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from mlforecast import MLForecast
from mlforecast.lag_transforms import RollingMean

from .config import MODELO_A, MODELO_B, MODELO_C, LightGBMConfig

COLUMNAS_SERIE = ["unique_id", "ds", "y"]


def crear_mlforecast(nombre, config):
    """Crear MLForecast con la misma configuración para los tres enfoques."""
    return MLForecast(
        models={nombre: LGBMRegressor(**config.parametros_modelo)},
        freq=config.frecuencia,
        lags=list(config.lags),
        lag_transforms={
            1: [RollingMean(window_size=w) for w in config.ventanas_media]
        },
        date_features=["month"],
    )


def validar_historico(df_hist, config):
    """Comprobar que las series son válidas y cada artículo tiene un solo cluster."""
    cluster = config.columna_segmento
    columnas = COLUMNAS_SERIE + [cluster]

    faltantes = [col for col in columnas if col not in df_hist.columns]
    if faltantes:
        raise ValueError(f"Faltan columnas: {faltantes}")

    if df_hist.empty or df_hist[columnas].isna().any().any():
        raise ValueError("El histórico está vacío o contiene datos faltantes.")

    datos = df_hist.copy()
    datos["ds"] = pd.to_datetime(datos["ds"])
    datos["y"] = pd.to_numeric(datos["y"], errors="raise")

    if datos.duplicated(["unique_id", "ds"]).any():
        raise ValueError("Hay más de una venta por artículo y mes.")
    if (datos.groupby("unique_id")[cluster].nunique() > 1).any():
        raise ValueError("Un artículo está asignado a varios clusters.")
    if not np.isfinite(datos["y"]).all() or (datos["y"] < 0).any():
        raise ValueError("La demanda debe tener valores finitos y no negativos.")
    if datos.groupby("unique_id")["ds"].max().nunique() != 1:
        raise ValueError("Las series deben terminar en el mismo mes.")
    if config.min_articulos_cluster < 1:
        raise ValueError("min_articulos_cluster debe ser positivo.")

    return datos.sort_values(["unique_id", "ds"]).reset_index(drop=True)


def entrenar_predecir_global(df_hist, horizonte, config, incluir_cluster=False):
    """Entrenar A (sin cluster) o B (cluster como variable estática)."""
    cluster = config.columna_segmento
    nombre = MODELO_B if incluir_cluster else MODELO_A

    # A usa solo la serie; B también incorpora el cluster como característica.
    columnas = COLUMNAS_SERIE + ([cluster] if incluir_cluster else [])
    datos = df_hist[columnas].copy()
    estaticas = [cluster] if incluir_cluster else []

    if incluir_cluster:
        datos[cluster] = datos[cluster].astype("category")

    modelo = crear_mlforecast(nombre, config)
    modelo.fit(datos, static_features=estaticas)

    pred = modelo.predict(h=horizonte).rename(columns={nombre: "y_pred"})
    pred["modelo"] = nombre
    return pred, modelo


def entrenar_predecir_por_cluster(df_hist, horizonte, config, pred_a):
    """Entrenar C por segmento y usar A cuando haya pocos artículos."""
    cluster = config.columna_segmento
    modelos = {}
    partes = []
    resumen = []

    for segmento, grupo in df_hist.groupby(cluster, observed=True):
        n_articulos = grupo["unique_id"].nunique()
        especializado = n_articulos >= config.min_articulos_cluster

        if especializado:
            # Un LightGBM entrenado únicamente con artículos del segmento.
            modelo = crear_mlforecast("C_cluster", config)
            modelo.fit(grupo[COLUMNAS_SERIE].copy(), static_features=[])
            pred = modelo.predict(h=horizonte).rename(columns={"C_cluster": "y_pred"})
            modelos[str(segmento)] = modelo
        else:
            # No entrenar otro modelo: reutilizar predicciones del global A.
            ids = grupo["unique_id"].unique()
            pred = pred_a.loc[
                pred_a["unique_id"].isin(ids), ["unique_id", "ds", "y_pred"]
            ].copy()

        # Estas columnas se asignan en AMBOS casos, después del if/else.
        metodo = "especializado" if especializado else "fallback_A"
        pred["modelo"] = MODELO_C
        pred[cluster] = segmento
        pred["metodo_cluster"] = metodo

        partes.append(pred)  # Guardar un DataFrame por segmento.
        resumen.append({cluster: segmento, "articulos": n_articulos, "metodo": metodo})

    if not partes:
        raise ValueError("No hay clusters para entrenar el enfoque C.")

    pred_c = pd.concat(partes, ignore_index=True)  # Unir todos los segmentos.
    return pred_c, modelos, pd.DataFrame(resumen)


def entrenar_predecir_tres_enfoques(df_hist, horizonte, config, verbose=False):
    """Ejecutar A/B/C y devolver (predicciones, modelos, resumen)."""
    if not isinstance(horizonte, int) or horizonte < 1:
        raise ValueError("horizonte debe ser un entero positivo.")

    datos = validar_historico(df_hist, config)

    # 1. Entrenar y predecir los tres enfoques.
    pred_a, modelo_a = entrenar_predecir_global(datos, horizonte, config)
    pred_b, modelo_b = entrenar_predecir_global(datos, horizonte, config, incluir_cluster=True)
    pred_c, modelos_c, resumen = entrenar_predecir_por_cluster(datos, horizonte, config, pred_a)

    # 2. Apilar sus predicciones en una sola tabla.
    pred = pd.concat([pred_a, pred_b, pred_c], ignore_index=True)
    pred["ds"] = pd.to_datetime(pred["ds"])

    # 3. Agregar el cluster a A y B solo para análisis posterior.
    #    No significa que el enfoque A utilizara esa columna para entrenarse.
    cluster = config.columna_segmento
    meta = datos[["unique_id", cluster]].drop_duplicates() # Identificamos el cluster de cada código 
    pred = pred.drop(columns=[cluster], errors="ignore").merge(  #en predicciones sale varias veces el articulo ese tiene un solo cluster manytoone
        meta, on="unique_id", how="left", validate="many_to_one"
    )

    # 4. Comprobar que cada enfoque predijo todos los artículos y meses.
    if pred.duplicated(["modelo", "unique_id", "ds"]).any():
        raise ValueError("Hay predicciones duplicadas para un modelo/artículo/mes.")

    fecha_final = datos["ds"].max()
    meses_futuros = pd.date_range(fecha_final, periods=horizonte + 1, freq=config.frecuencia)[1:]
    esperados = pd.MultiIndex.from_product(
        [datos["unique_id"].unique(), meses_futuros], names=["unique_id", "ds"]
    )
    for nombre, grupo in pred.groupby("modelo"):
        obtenidos = pd.MultiIndex.from_frame(grupo[["unique_id", "ds"]])
        if len(obtenidos) != len(esperados) or not obtenidos.sort_values().equals(esperados.sort_values()):
            raise ValueError(f"Predicciones incompletas para {nombre}.")
        if not np.isfinite(grupo["y_pred"]).all():
            raise ValueError(f"Predicciones no finitas para {nombre}.")

    # 5. Devolver predicciones consolidadas, modelos y resumen.
    columnas = ["unique_id", "ds", "y_pred", "modelo", cluster, "metodo_cluster"]
    pred = pred[columnas].sort_values(["modelo", "unique_id", "ds"]).reset_index(drop=True)

    if verbose:
        print("Artículos por cluster y método usado:")
        print(resumen.to_string(index=False))
        print("Predicciones por enfoque:", pred.groupby("modelo").size().to_dict())

    return pred, {"A": modelo_a, "B": modelo_b, "C": modelos_c}, resumen
