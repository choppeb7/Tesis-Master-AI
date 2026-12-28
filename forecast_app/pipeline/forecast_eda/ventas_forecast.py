import pandas as pd

from .eda_config import MESES_EVALUACION, MESES_HISTORICO_EDA
from .eda_matrix_preparation import extraer_fecha_desde_columna_venta


ARCHIVO_VENTAS_FORECAST = "ventas_para_forecast.csv"
PREFIJO_REENTRENAMIENTO = "reentrenamiento_"
COLUMNA_MESES_TEST = "meses_test_serie_forecast"
COLUMNA_DIFERENCIA_NOTA = "diferencia_por_nota_credito"
COLUMNA_MESES_DIFERENCIA_NOTA = "meses_diferencia_por_nota_credito"
ETIQUETA_DIFERENCIA_NOTA = "Diferencia por nota de crédito"


def dividir_periodos_forecast(periodos, meses_evaluacion=MESES_EVALUACION):
    """Separa un calendario mensual ordenado en entrenamiento y test."""
    if not 0 < meses_evaluacion < len(periodos):
        raise ValueError("El horizonte de test debe ser positivo y menor que el histórico.")
    return periodos[:-meses_evaluacion], periodos[-meses_evaluacion:]


def construir_ventas_para_forecast(
    movimientos, ventas_comerciales, columnas_venta, fecha_fin_exclusiva,
    meses_evaluacion=MESES_EVALUACION,
):
    """Genera la serie de evaluación y la serie completa de reentrenamiento."""
    if len(columnas_venta) != MESES_HISTORICO_EDA:
        raise ValueError(f"Se requieren {MESES_HISTORICO_EDA} columnas mensuales para forecast.")

    fin_exclusivo = pd.Timestamp(fecha_fin_exclusiva)
    meses = pd.DatetimeIndex([extraer_fecha_desde_columna_venta(c) for c in columnas_venta])
    ultimo_mes = (fin_exclusivo - pd.Timedelta(days=1)).to_period("M").start_time
    if not meses.equals(pd.date_range(meses[0], ultimo_mes, freq="MS")):
        raise ValueError("Las columnas de forecast deben cubrir meses consecutivos hasta la fecha de extracción.")

    _, meses_test = dividir_periodos_forecast(meses, meses_evaluacion)
    corte_train = meses_test[0]
    codigos = pd.Index(
        ventas_comerciales["codigo_articulo"].astype("string").str.strip(),
        name="codigo_articulo",
    )
    if codigos.hasnans or not codigos.is_unique:
        raise ValueError("Los códigos usados para la serie de forecast deben ser únicos y no nulos.")

    ventas = movimientos.copy()
    ventas["codigo_articulo"] = ventas["codigo_articulo"].astype("string").str.strip()
    ventas["mes"] = pd.to_datetime(ventas["fecha_imputacion"]).dt.to_period("M").dt.to_timestamp()
    ventas["fecha_disponible"] = pd.to_datetime(ventas["fecha_disponible"])
    ventas["cantidad_neta"] = pd.to_numeric(ventas["cantidad_neta"], errors="raise")
    notas = ventas.loc[ventas["es_nota_credito"].eq(1)].copy()
    notas["mes_documento"] = pd.to_datetime(notas["fecha_documento"]).dt.to_period("M").dt.to_timestamp()
    ventas = ventas.loc[ventas["afecta_forecast"].eq(1) & ventas["fecha_disponible"].lt(fin_exclusivo)]

    def sumar_por_mes(datos, columna_mes="mes"):
        matriz = datos.groupby(["codigo_articulo", columna_mes])["cantidad_neta"].sum().unstack()
        return matriz.reindex(index=codigos, columns=meses).fillna(0)

    def matriz_evaluacion(datos):
        disponible_en_su_tramo = datos["mes"].ge(corte_train) | datos["fecha_disponible"].lt(corte_train)
        return sumar_por_mes(datos.loc[disponible_en_su_tramo]).clip(lower=0)

    completo = sumar_por_mes(ventas).clip(lower=0)
    evaluacion = matriz_evaluacion(ventas)

    comercial = ventas_comerciales[columnas_venta].apply(pd.to_numeric, errors="raise").fillna(0)
    comercial.index = codigos
    comercial.columns = meses
    comercial_sin_notas = comercial - sumar_por_mes(notas, "mes_documento")
    evaluacion_sin_notas = matriz_evaluacion(ventas.loc[ventas["es_nota_credito"].eq(0)])
    brecha = evaluacion - comercial
    brecha_sin_notas = evaluacion_sin_notas - comercial_sin_notas
    diferencias_mensuales = brecha.abs().gt(1e-9) & (brecha - brecha_sin_notas).abs().gt(1e-9)

    evaluacion.columns = columnas_venta
    completo.columns = [PREFIJO_REENTRENAMIENTO + columna for columna in columnas_venta]
    resultado = pd.concat([evaluacion, completo], axis=1)
    resultado[COLUMNA_MESES_TEST] = meses_evaluacion
    resultado[COLUMNA_DIFERENCIA_NOTA] = diferencias_mensuales.any(axis=1)
    etiquetas_mes = meses.strftime("%Y-%m")
    resultado[COLUMNA_MESES_DIFERENCIA_NOTA] = diferencias_mensuales.apply(
        lambda diferencias: "|".join(etiquetas_mes[diferencias.to_numpy()]), axis=1,
    )
    return resultado


def validar_corte_ventas_forecast(df, meses_evaluacion):
    if COLUMNA_MESES_TEST not in df or not df[COLUMNA_MESES_TEST].eq(meses_evaluacion).all():
        raise ValueError("El corte de la serie de forecast difiere de la configuración. Regenera desde P01.")
