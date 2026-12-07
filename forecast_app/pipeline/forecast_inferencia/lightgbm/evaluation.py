"""Evaluación de los tres enfoques LightGBM del Pipeline 05.

Este módulo NO entrena ni pronostica: recibe predicciones junto a ventas reales.
Reutiliza las métricas de StatsForecast para que la comparación sea consistente.

Columnas de entrada obligatorias:
    unique_id, ds, y, y_pred, modelo
Columnas opcionales:
    segmento_cluster, ventana
"""

import numpy as np
import pandas as pd

from ..metrics import calcular_metricas, evaluando_metricas_por_articulo_modelo


MODELOS = ("A_global", "B_global_cluster", "C_por_cluster_hibrido")


def preparar_predicciones_evaluacion(df_eval):
    """Revisar que las predicciones estén completas y sean comparables."""

    # 1. Comprobar que recibimos datos y todas las columnas necesarias.
    columnas = ["unique_id", "ds", "y", "y_pred", "modelo"]
    faltantes = [col for col in columnas if col not in df_eval.columns]

    if faltantes:
        raise ValueError(f"Faltan columnas: {faltantes}")
    if df_eval.empty:
        raise ValueError("No hay predicciones para evaluar.")

    # 2. Trabajar sobre una copia para no modificar el DataFrame original.
    datos = df_eval.copy()
    datos["ds"] = pd.to_datetime(datos["ds"])
    datos["y"] = pd.to_numeric(datos["y"])
    datos["y_pred"] = pd.to_numeric(datos["y_pred"])

    # 3. Rechazar datos incompletos, infinitos o demanda real negativa.
    if datos[columnas].isna().any().any():
        raise ValueError("Existen valores faltantes en las columnas obligatorias.")
    if not np.isfinite(datos[["y", "y_pred"]].to_numpy()).all():
        raise ValueError("Existen ventas o predicciones infinitas.")
    if (datos["y"] < 0).any():
        raise ValueError("La demanda real debe ser no negativa.")

    # 4. Igualar el tratamiento del Pipeline 05: ninguna predicción negativa.
    #    Este recorte se aplica a la evaluación final, no durante la recursión.
    datos["y_pred"] = datos["y_pred"].clip(lower=0)

    # 5. Verificar que haya una única predicción por artículo, fecha y modelo.
    #    Si existen varias ventanas, diferenciarlas también por su número.
    claves = ["unique_id", "ds"]
    if "ventana" in datos.columns:
        claves = ["ventana"] + claves

    if datos.duplicated(["modelo"] + claves).any():
        raise ValueError("Hay predicciones repetidas por modelo, artículo y fecha.")

    # 6. Todos los modelos deben predecir los mismos artículos y meses,
    #    y tener los mismos valores reales (y) para esas observaciones.
    referencia = None

    for nombre, grupo in datos.groupby("modelo"):
        reales = grupo[claves + ["y"]].sort_values(claves).reset_index(drop=True)

        if referencia is None:
            referencia = reales
        elif not reales.equals(referencia):
            raise ValueError(
                f"El modelo {nombre} no tiene las mismas fechas, artículos o ventas reales."
            )

    return datos


def calcular_resumen_global(df_eval):
    """Métricas por modelo, con prioridad al error acumulado POR ARTÍCULO."""
    resultados = []

    # 1. Separar las predicciones de cada arquitectura A, B y C.
    for nombre, grupo in df_eval.groupby("modelo"):

        # 2. Reutilizar el módulo de métricas actual para WAPE, RMSE, MAE, etc.
        #    Devuelve un DataFrame de una fila; quitar el ID del primer artículo.
        metricas = calcular_metricas(grupo).drop(
            columns=["unique_id", "caso_demanda_test", "WAPE_ranking"],
            errors="ignore",
        )
        metricas = metricas[["WAPE", "RMSE", "MAE", "error_absoluto_total"]].copy()

        # 3. Calcular demanda acumulada de CADA ARTÍCULO, por separado.
        #    Con varias ventanas, se evalúa cada horizonte de forma independiente.
        columnas_grupo = ["unique_id"]
        if "ventana" in grupo.columns:
            columnas_grupo.append("ventana")

        totales_articulo = grupo.groupby(columnas_grupo, as_index=False)[
            ["y", "y_pred"]
        ].sum()

        # 4. Aplicar valor absoluto ANTES de sumar entre artículos.
        #    Así no se compensan faltantes de un producto con excesos de otro.
        error_articulo = totales_articulo["y"] - totales_articulo["y_pred"]
        error_horizonte_total = error_articulo.abs().sum()

        # 5. Denominador: demanda real del mismo conjunto de artículos/ventanas.
        demanda_total = totales_articulo["y"].sum()
        if demanda_total > 0:
            error_horizonte_pct = 100 * error_horizonte_total / demanda_total
        else:
            error_horizonte_pct = np.nan

        # 6. Sesgo neto GLOBAL con signo: solo para diagnóstico.
        #    Convención de metrics.py: positivo = SUBpronóstico.
        #    No confundir este sesgo con el error_horizonte_total.
        bias_firmado = error_articulo.sum()
        sesgo_pct = 100 * bias_firmado / demanda_total if demanda_total > 0 else np.nan

        # 7. Guardar resultados; reemplazar la magnitud del sesgo GLOBAL
        #    del helper original por la SUMA de magnitudes POR ARTÍCULO.
        metricas["modelo"] = nombre
        metricas["articulos"] = grupo["unique_id"].nunique()
        metricas["observaciones"] = len(grupo)
        metricas["error_horizonte_total"] = error_horizonte_total
        metricas["error_horizonte_pct"] = error_horizonte_pct
        metricas["bias_total_abs_periodo_evaluacion"] = error_horizonte_total
        metricas["bias_firmado"] = bias_firmado
        metricas["sesgo_pct"] = sesgo_pct

        resultados.append(metricas)

    # 8. Primero ordenar por el objetivo operativo; WAPE como desempate.
    return pd.concat(resultados, ignore_index=True).sort_values(
        ["error_horizonte_total", "WAPE", "RMSE", "modelo"],
        na_position="last",
    ).reset_index(drop=True)



def evaluar_enfoques(df_eval, columna_segmento="segmento_cluster"):
    """Evaluar A/B/C globalmente, por artículo y por cluster."""
    datos = preparar_predicciones_evaluacion(df_eval)

    # 1. Métricas globales para comparar las arquitecturas.
    globales = calcular_resumen_global(datos)

    # 2. Métricas por artículo del Pipeline 05 (misma lógica que StatsForecast).
    #    Si existen varias ventanas, evaluar cada una por separado para
    #    no compensar errores de horizontes temporales distintos.
    if "ventana" in datos.columns:
        partes = []
        for numero, grupo in datos.groupby("ventana"):
            resumen = evaluando_metricas_por_articulo_modelo(grupo)
            resumen["ventana"] = numero
            partes.append(resumen)
        por_articulo = pd.concat(partes, ignore_index=True)
    else:
        por_articulo = evaluando_metricas_por_articulo_modelo(datos)

    # 3. Ahora analizar el rendimiento de los distintas metodologias lightgbm considerando una segmentacion por cluster. Evaluar si destaca ciertas metodologias en ciertos clusters
    por_segmento = []
    if columna_segmento in datos.columns:
        if datos[columna_segmento].isna().any():
            raise ValueError("Existen artículos sin cluster asignado.")

        for segmento, grupo in datos.groupby(columna_segmento, observed=True):
            resumen = calcular_resumen_global(grupo)
            resumen[columna_segmento] = segmento
            por_segmento.append(resumen)

    return {
        "global": globales,
        "articulos": por_articulo,
        "segmentos": pd.concat(por_segmento, ignore_index=True)
        if por_segmento else pd.DataFrame(),
    }



def comparar_enfoques(metricas_globales):
    """Comparar mejoras de WAPE y sesgo entre los enfoques A, B y C."""

    # 1. Utilizar el nombre del modelo para consultar sus métricas.
    tabla = metricas_globales.set_index("modelo")

    # 2. Definir las tres comparaciones de nuestra investigación.
    pares = [
        ("A_global", "B_global_cluster"),
        ("B_global_cluster", "C_por_cluster_hibrido"),
        ("A_global", "C_por_cluster_hibrido"),
    ]

    resultados = []

    for referencia, alternativa in pares:
        if referencia not in tabla.index or alternativa not in tabla.index:
            raise ValueError(f"Faltan métricas de {referencia} o {alternativa}.")

        ref = tabla.loc[referencia]
        alt = tabla.loc[alternativa]

        # 3. Valores positivos indican que la alternativa mejora
        #    respecto al modelo de referencia.
        resultados.append({

            # Modelos comparados
            "referencia": referencia,
            "alternativa": alternativa,

            # OBJETIVO PRINCIPAL: error total del horizonte por artículo.
            "error_horizonte_referencia": ref["error_horizonte_total"],
            "error_horizonte_alternativa": alt["error_horizonte_total"],
            "mejora_error_horizonte": (
                ref["error_horizonte_total"] - alt["error_horizonte_total"]
            ),
            "error_horizonte_pct_referencia": ref["error_horizonte_pct"],
            "error_horizonte_pct_alternativa": alt["error_horizonte_pct"],
            "mejora_error_horizonte_pp": (
                ref["error_horizonte_pct"] - alt["error_horizonte_pct"]
            ),
            # CALIDAD MENSUAL: el WAPE sigue siendo complementario.
            "WAPE_referencia": ref["WAPE"],
            "WAPE_alternativa": alt["WAPE"],
            "mejora_WAPE_pp": ref["WAPE"] - alt["WAPE"],

            "error_absoluto_referencia": ref["error_absoluto_total"],
            "error_absoluto_alternativa": alt["error_absoluto_total"],
            "mejora_error_absoluto": (
                ref["error_absoluto_total"] - alt["error_absoluto_total"]
            ),
            # DIAGNÓSTICO: el signo positivo indica subpronóstico.
            "bias_firmado_referencia": ref["bias_firmado"],
            "bias_firmado_alternativa": alt["bias_firmado"],
            "sesgo_pct_referencia": ref["sesgo_pct"],
            "sesgo_pct_alternativa": alt["sesgo_pct"],
        })

    return pd.DataFrame(resultados)



def seleccionar_mejor_enfoque(metricas_globales):
    """Elegir A/B/C por menor ERROR DEL HORIZONTE en VALIDACIÓN."""
    tabla = metricas_globales[
        metricas_globales["modelo"].isin(MODELOS)
    ].copy()

    # 1. Necesitamos exactamente una fila por cada arquitectura.
    if len(tabla) != len(MODELOS) or tabla["modelo"].duplicated().any():
        raise ValueError("Se necesita una fila por modelo A/B/C.")

    # 2. El error absoluto del horizonte es válido incluso con demanda cero.
    if not np.isfinite(tabla["error_horizonte_total"].to_numpy(dtype=float)).all():
        raise ValueError("El error del horizonte contiene valores no finitos.")

    # 3. Prioridad: error acumulado por artículo, WAPE, RMSE, MAE.
    #    WAPE puede ser NaN si toda la demanda es cero: el error del
    #    horizonte sigue permitiendo ordenar las alternativas.
    tabla = tabla.sort_values(
        ["error_horizonte_total", "WAPE", "RMSE", "MAE", "modelo"],
        na_position="last",
    )

    # 4. Devolver solamente el nombre del modelo ganador.
    return tabla.iloc[0]["modelo"]


def seleccionar_mejor_modelo_por_articulo_lightgbm(df_articulos):
    """
    Selecciona el mejor enfoque LightGBM por artículo.
    Si hay varias ventanas por artículo-modelo, primero consolida.
    """

    columnas_agrupacion = ["unique_id", "modelo"]
    if "segmento_cluster" in df_articulos.columns:
        columnas_agrupacion.append("segmento_cluster")

    if "ventana" in df_articulos.columns:
        df_base = (
            df_articulos
            .groupby(columnas_agrupacion, as_index=False)
            .agg({
                "bias_total_abs_periodo_evaluacion": "mean",
                "error_horizonte_pct": "mean",
                "WAPE": "mean",
                "RMSE": "mean",
                "MAE": "mean"
            })
        )
    else:
        df_base = df_articulos.copy()

    df_mejor = (
        df_base
        .sort_values(
            by=[
                "unique_id",
                "bias_total_abs_periodo_evaluacion",
                "error_horizonte_pct",
                "WAPE",
                "RMSE",
                "MAE"
            ],
            ascending=[True, True, True, True, True, True]
        )
        .groupby("unique_id", as_index=False)
        .first()
        .rename(columns={"modelo": "best_model"})
    )

    return df_mejor

def resumir_ganadores_por_articulo(df_ganadores_articulo):
    """
    Resume cuántos artículos ganó cada enfoque LightGBM
    y su participación porcentual.

    Input:
        df_ganadores_articulo:
        unique_id | best_model | métricas...

    Output:
        best_model | articulos | pct
    """

    # 1. Contar los artículos ganados por cada metodología.
    df_resumen_ganadores = (
        df_ganadores_articulo["best_model"]
        .value_counts(dropna=False)
        .rename_axis("best_model")
        .reset_index(name="articulos")
    )

    # 2. Calcular el porcentaje de participación.
    df_resumen_ganadores["pct"] = (
        100 * df_resumen_ganadores["articulos"]
        / df_resumen_ganadores["articulos"].sum()
    )

    return df_resumen_ganadores




def resumir_ganadores_por_cluster(
    df_ganadores_articulo,
    columna_segmento="segmento_cluster"
):
    """
    Resume la distribución del modelo ganador dentro de cada cluster.

    INPUT:
        df_ganadores_articulo:
            DataFrame con una fila por artículo ganador.

            Formato esperado:
            unique_id | best_model | segmento_cluster

    OUTPUT:
        df_resumen:
            segmento_cluster | best_model | articulos | pct
    """

    columnas_requeridas = ["best_model", columna_segmento]

    if not set(columnas_requeridas).issubset(df_ganadores_articulo.columns):
        raise ValueError(
            f"Faltan columnas requeridas: {columnas_requeridas}"
        )

    if df_ganadores_articulo.empty:
        raise ValueError("df_ganadores_articulo está vacío.")

    # 1. Contar cuántos artículos ganó cada modelo dentro de cada cluster.
    df_resumen = (
        df_ganadores_articulo
        .groupby([columna_segmento, "best_model"], as_index=False)
        .size()
        .rename(columns={"size": "articulos"})
    )

    # 2. Calcular el total de artículos por cluster.
    df_resumen["total_cluster"] = (
        df_resumen
        .groupby(columna_segmento)["articulos"]
        .transform("sum")
    )

    # 3. Calcular el porcentaje dentro de cada cluster.
    df_resumen["pct"] = (
        100 * df_resumen["articulos"] / df_resumen["total_cluster"]
    )

    return df_resumen