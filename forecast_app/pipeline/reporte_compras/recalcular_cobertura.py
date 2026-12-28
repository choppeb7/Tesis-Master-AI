"""Actualiza el reporte de Compras con pronósticos e inventario guardados."""

import re

import numpy as np
import pandas as pd

from ..data_preparation.inventory_rules import calcular_stock_maximo_y_sugerido
from ..data_preparation.manufacturer_params import (
    COLUMNA_COBERTURA,
    COLUMNA_PLAZO_FABRICANTE,
    interpretar_fabricante_stock,
)
from ..forecast_eda.eda_config import RUTA_INPUT_FORECAST_FILTER
from ..forecast_eda.ventas_forecast import COLUMNA_DIFERENCIA_NOTA
from ..forecast_inferencia import forecast_config as cfg
from ..forecast_inferencia.export_results import calcular_demanda_y_compra
from .consolidar_reporte_compras import consolidar_datos_compras, exportar_excel_compras


RUTAS_BASE_COBERTURA = (RUTA_INPUT_FORECAST_FILTER, cfg.RUTA_EXPORTACION, cfg.RUTA_FORECAST_COMPLETO)


def normalizar_parametros_sin_cobertura(parametros):
    return parametros.assign(
        marca_fabricante=parametros["marca_fabricante"].astype("string").str.strip().str.upper(),
        fabricante_stock=interpretar_fabricante_stock(parametros["fabricante_stock"]),
        codigo_fabricante=pd.to_numeric(parametros["codigo_fabricante"]),
        **{COLUMNA_PLAZO_FABRICANTE: pd.to_numeric(parametros[COLUMNA_PLAZO_FABRICANTE], errors="coerce")},
    ).set_index("marca_fabricante", verify_integrity=True)[
        ["codigo_fabricante", "fabricante_stock", COLUMNA_PLAZO_FABRICANTE]
    ].sort_index()


def calcular_reporte_cobertura(parametros):
    """Construye en memoria el reporte con la nueva cobertura y el corte anterior."""
    ruta = cfg.RUTA_FORECAST_COMPLETO
    if not ruta.is_file() or any(
        fuente.stat().st_mtime_ns > ruta.stat().st_mtime_ns
        for fuente in (RUTA_INPUT_FORECAST_FILTER, cfg.RUTA_EXPORTACION)
    ):
        raise ValueError("Falta un pronóstico completo de la corrida vigente. Ejecuta el Pipeline 05 para regenerarlo.")

    with pd.ExcelFile(ruta) as libro:
        configuracion_base = libro.parse("Fabricantes")
        completo = libro.parse("Forecast", dtype={"unique_id": "string"})
    anterior = normalizar_parametros_sin_cobertura(configuracion_base)
    nueva = normalizar_parametros_sin_cobertura(parametros)
    if not anterior.equals(nueva):
        raise ValueError("Cambió algún fabricante, su condición de stock o su plazo de entrega. Guarda los parámetros y ejecuta el pipeline maestro.")

    meses = sorted(col for col in completo if re.fullmatch(r"forecast_\d{4}_\d{2}", col))
    if len(meses) != cfg.MESES_FORECAST_FUTURO or not np.isfinite(completo[meses].to_numpy(dtype=float)).all():
        raise ValueError("El archivo de pronósticos completos no cubre los ocho meses. Regenera el Pipeline 05.")

    clave = "codigo_articulo"
    columnas_modelo = {clave, "segmento_cluster", "familia", "best_model", COLUMNA_DIFERENCIA_NOTA}
    ganadores = pd.read_excel(
        cfg.RUTA_EXPORTACION, usecols=lambda columna: columna in columnas_modelo,
        dtype={clave: "string"},
    )
    base = pd.read_excel(RUTA_INPUT_FORECAST_FILTER, dtype={clave: "string"})
    if set(completo["unique_id"]) != set(ganadores[clave]) or not set(ganadores[clave]).issubset(base[clave]):
        raise ValueError("El catálogo, los modelos ganadores y el forecast completo son de corridas distintas.")

    marcas = parametros["marca_fabricante"].astype("string").str.strip().str.upper()
    coberturas = pd.to_numeric(parametros[COLUMNA_COBERTURA]).set_axis(marcas)
    cobertura_articulo = base["marca_fabricante"].astype("string").str.strip().str.upper().map(coberturas)
    base["requiere_revision_parametro_cobertura"] = cobertura_articulo.isna()
    base[COLUMNA_COBERTURA] = cobertura_articulo.fillna(0)
    base = calcular_stock_maximo_y_sugerido(base)

    datos_operativos = ganadores.merge(
        base[[clave, COLUMNA_COBERTURA, "stock_disponible_proyectado"]],
        on=clave, validate="one_to_one",
    )
    resultado, _ = calcular_demanda_y_compra(datos_operativos, completo, meses)
    return consolidar_datos_compras(base, {"df_resultado_final": resultado})


def recalcular_reporte_cobertura(parametros, ruta_salida):
    """Genera el Excel de Compras con los valores de la simulación."""
    df_compras, grupos = calcular_reporte_cobertura(parametros)
    return df_compras, exportar_excel_compras(df_compras, grupos, ruta_salida)
