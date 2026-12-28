"""Dashboard de Compras. Ejecutar con streamlit run streamlit_app/reabastecimiento.py."""

from base64 import b64encode
from datetime import datetime, timedelta, timezone
from html import escape
from io import BytesIO
import json
from math import ceil, isinf
from numbers import Real
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import BadZipFile

from openpyxl.utils.exceptions import InvalidFileException
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for ruta in (PROJECT_ROOT, PROJECT_ROOT / "forecast_app"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

from pipeline.data_preparation.inventory_rules import SIN_STOCK_FISICO
from pipeline.data_preparation.manufacturer_params import (
    COLUMNA_COBERTURA,
    RUTA_FABRICANTES,
    cargar_fabricantes_parametrizados,
    obtener_fabricantes_considerados,
    validar_excel_fabricantes,
)
from pipeline.forecast_eda.ventas_forecast import COLUMNA_DIFERENCIA_NOTA, ETIQUETA_DIFERENCIA_NOTA
from pipeline.forecast_inferencia.forecast_config import NOMBRE_MODELO_DUMMY, TABLES_DIR, VENTANA_DUMMY
from pipeline.forecast_inferencia.metrics import calcular_metricas
from pipeline.forecast_inferencia.model_selection import COLUMNA_BIAS_ABSOLUTO
from pipeline.reporte_compras.consolidar_reporte_compras import (
    MESES,
    exportar_excel_compras,
    grupos_columnas_compras,
)
from pipeline.reporte_compras.recalcular_cobertura import (
    RUTAS_BASE_COBERTURA,
    calcular_reporte_cobertura,
    recalcular_reporte_cobertura,
)
from scripts.prueba_webhook import consultar_webhook
from scripts.run_master import RUTA_BLOQUEO, RUTA_ESTADO, RUTA_LOG, RUTA_P06, RUTA_REPORTE


NOMBRE_PANEL = "ReabastinAItor"
RUTA_LOGO = Path(__file__).resolve().parent / "assets" / "cerosa.png"
RUTA_LOGO_N8N = RUTA_LOGO.with_name("n8n-symbol.svg")
RUTA_SERIE_MENSUAL = TABLES_DIR / "08_serie_mensual_train_test_forecast.xlsx"
RUTA_EVALUACION_MENSUAL = TABLES_DIR / "01_evaluacion_mensual_por_modelo.xlsx"
RUTA_RANKING_MODELOS = TABLES_DIR / "01b_metricas_consolidadas_por_articulo_y_modelo.xlsx"
COLOR_HISTORICO = "#4F8BD6"
COLOR_DUMMY = "#FFFFFF"
COLOR_REAL_TRAIN = "#FFFFFF"
COLOR_REAL_TEST = "#36A66A"
COLOR_PRONOSTICO_TEST = "#4285EE"
COLOR_MODELO_GANADOR = "#C49AF2"
URL_WEBHOOK_INFINITO = "https://N8N-Jarvis-Hoppe.onrender.com/webhook-test/8da74f45-2243-413b-96ff-d1e8fa053479"
FABRICANTE = "Fabricante"
PERFIL = "perfil de demanda"
ALCANCE = "clasificación alcance inventario 24m"
MONTO_INVENTARIO = "Monto de inventario"
SEGMENTO = "metodología de reabastecimiento"
REORDEN = "Clasificación de reorden"
MESES_REORDEN = "Meses hasta reorden"
COLORES_REORDEN = {
    "Urgente - por debajo del punto de reorden": "#FF4B36",
    "En punto de reorden": "#FFA94D",
    "Próximo a reorden en hasta 1 mes": "#FF8C42",
    "Próximo a reorden en más de 1 y hasta 2 meses": "#FFE85B",
    "Próximo a reorden en más de 2 y hasta 3 meses": "#63BE7B",
    "Reorden en más de 3 meses": "#63BE7B",
    "No aplica": "#B6B6B6",
    "Sin clasificar": "#D8DDE2",
}
CRITERIOS_PRIORIDAD = (
    "Urgente - por debajo del punto de reorden",
    "Próximo a reorden en hasta 1 mes",
    "Próximo a reorden en más de 1 y hasta 2 meses",
)
MIME_EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FILTROS_EXPORTACION = {
    "Código de artículo": "exportar_codigo_articulo",
    FABRICANTE: "exportar_fabricante",
    "Descripción en idioma extranjero": "exportar_descripcion_extranjera",
    "Grupo de artículos": "exportar_grupo_articulo",
}
COLUMNAS_EXCEL_ALCANCE = {
    "Código de artículo": "Código de artículo",
    "Descripción del artículo": "Descripción del artículo",
    FABRICANTE: FABRICANTE,
    "Ultimo precio compra": "Último precio de compra",
    "Stock": "Stock en mano",
    MONTO_INVENTARIO: MONTO_INVENTARIO,
    "venta promedio mensual 24m": "Venta promedio mensual de 24 meses",
    "alcance de inventario en meses": "Alcance de inventario en meses",
    ALCANCE: "Clasificación de alcance",
}
COLUMNAS_PANEL = {
    FABRICANTE, PERFIL, ALCANCE, SEGMENTO, REORDEN, MESES_REORDEN,
    "best_model",
}
COLUMNAS_FICHA_ARTICULO = {
    "Código de artículo": "Código",
    "Descripción del artículo": "Descripción",
    FABRICANTE: "Fabricante",
    "Grupo de artículos": "Grupo",
    PERFIL: "Perfil de demanda",
    SEGMENTO: "Metodología de reabastecimiento",
    "best_model": "Modelo ganador",
    ETIQUETA_DIFERENCIA_NOTA: ETIQUETA_DIFERENCIA_NOTA,
    "venta promedio mensual 24m": "Venta promedio mensual (24 meses)",
    "Stock": "Stock en mano",
    "Stock disponible proyectado": "Stock disponible proyectado",
    "punto stock mínimo": "Punto de reorden",
    COLUMNA_COBERTURA: "Meses objetivo de cobertura",
    "Stock máximo": "Stock máximo",
    "calculo_stock_maximo": "Cálculo del stock máximo",
    ALCANCE: "Clasificación de alcance",
    "alcance de inventario en meses": "Alcance de inventario (meses)",
    "demanda_proyectada": "Demanda proyectada",
    "compra_sugerida": "Compra sugerida",
}
ETIQUETAS_ABASTECIMIENTO = {
    "por_forecast_automatico": "Forecast automático",
    "sin_forecast_por_revision_manual": "Revisión manual",
    "sin_forecast_por_pedido_especial": "Artículo por proyecto (pedido especial)",
    "sin_forecast_infinito": "Inventario con alcance infinito",
    "sin_forecast_infinito_nuevo": "Inventario con alcance infinito nuevo",
    "sin_forecast_sin_demanda": "Sin demanda",
}
DIRECCIONES_ERROR = {
    "Subpronóstico": "Se quedó corto",
    "Sobrepronóstico": "Se pasó",
    "Exacto": "Coincide con la demanda real",
}


@st.cache_data(show_spinner=False)
def leer_excel(contenido):
    return pd.read_excel(
        BytesIO(contenido), sheet_name="Compras",
        dtype={"Código de artículo": "string"},
    )


@st.cache_data(show_spinner=False, max_entries=2)
def leer_serie_mensual(contenido):
    requeridas = {"unique_id", "ds", "periodo", "y_real", "y_pred", "best_model"}
    columnas = requeridas | {COLUMNA_DIFERENCIA_NOTA}
    serie = pd.read_excel(
        BytesIO(contenido), dtype={"unique_id": "string"}, parse_dates=["ds"],
        usecols=lambda columna: columna in columnas,
    )
    if faltantes := requeridas - set(serie):
        raise ValueError(f"Faltan columnas en la serie mensual: {sorted(faltantes)}")
    return serie


@st.cache_data(show_spinner=False, max_entries=2)
def leer_referencia_dummy(contenido):
    return pd.read_excel(
        BytesIO(contenido), dtype={"unique_id": "string"}, parse_dates=["ds"],
        usecols=["unique_id", "ds", "y", NOMBRE_MODELO_DUMMY],
    ).rename(columns={"y": "y_real_dummy"})


@st.cache_data(show_spinner=False, max_entries=2)
def leer_ranking_articulos(contenido):
    return pd.read_excel(
        BytesIO(contenido), dtype={"unique_id": "string"},
        usecols=[
            "unique_id", "modelo", "y_pred", COLUMNA_BIAS_ABSOLUTO,
            "error_horizonte_pct", "sesgo", "WAPE_ranking", "es_modelo_seleccionado",
        ],
    )


def graficar_serie_articulo(serie, codigo, promedio_train=None):
    figura = go.Figure()
    train = serie.loc[serie["periodo"].eq("Entrenamiento"), ["ds", "y_real"]]
    test = serie.loc[serie["periodo"].eq("Test"), ["ds", "y_real"]]
    extremos = pd.concat([train.nlargest(1, "ds"), test.nsmallest(1, "ds")])
    if len(extremos) == 2 and extremos["y_real"].notna().all():
        (fecha_train, venta_train), (fecha_test, venta_test) = extremos.itertuples(index=False, name=None)
        figura.add_shape(
            type="line", x0=fecha_train, y0=venta_train, x1=fecha_test, y1=venta_test,
            line={"color": COLOR_REAL_TRAIN, "width": 2.5}, layer="below",
        )

    tramos = (
        ("Entrenamiento", "y_real", "Entrenamiento · Venta real", COLOR_REAL_TRAIN, "solid"),
        ("Test", "y_real", "Test · Venta real", COLOR_REAL_TEST, "solid"),
        ("Test", "y_pred", "Test · Pronóstico ganador", COLOR_PRONOSTICO_TEST, "dash"),
        ("Forecast futuro", "y_pred", "Futuro · Pronóstico ganador", COLOR_MODELO_GANADOR, "dashdot"),
    )
    if promedio_train is not None:
        serie = serie.assign(**{NOMBRE_MODELO_DUMMY: promedio_train})
        tramos += (
            ("Entrenamiento", NOMBRE_MODELO_DUMMY, f"Entrenamiento · {NOMBRE_MODELO_DUMMY}", COLOR_DUMMY, "dot"),
        )
    for periodo, columna, etiqueta, color, estilo in tramos:
        puntos = serie.loc[serie["periodo"].eq(periodo) & serie[columna].notna()]
        if puntos.empty:
            continue
        tipo_dato = {"y_real": "Venta real", "y_pred": "Pronóstico ganador"}.get(columna, columna)
        figura.add_scatter(
            x=puntos["ds"], y=puntos[columna], name=etiqueta,
            mode="lines" if columna == NOMBRE_MODELO_DUMMY else "lines+markers",
            line={"color": color, "dash": estilo, "width": 2.5},
            marker={"size": 7}, cliponaxis=False,
            hovertemplate=(
                "Mes: %{x|%m/%Y}<br>"
                f"Intervalo: {periodo}<br>"
                f"{tipo_dato}: %{{y:,.2f}}<extra></extra>"
            ),
        )

    for periodo, color in (("Test", COLOR_REAL_TEST), ("Forecast futuro", COLOR_MODELO_GANADOR)):
        fechas = serie.loc[serie["periodo"].eq(periodo), "ds"]
        if not fechas.empty:
            figura.add_vline(x=fechas.min(), line_dash="dot", line_color=color, opacity=0.65)

    modelo = str(serie["best_model"].iloc[0])
    figura.update_layout(
        title={
            "text": f"Ventas y pronóstico · {escape(codigo)}",
            "subtitle": {"text": f"Modelo ganador: {escape(modelo)}"},
        },
        plot_bgcolor="#202838",
        xaxis={"title": "Mes", "tickformat": "%m/%Y", "dtick": "M3", "gridcolor": "#344155"},
        yaxis={"title": "Cantidad", "rangemode": "tozero", "gridcolor": "#344155"},
        legend={"title": {"text": "Intervalo y serie"}, "orientation": "h", "y": -0.22},
        hovermode="closest", height=500,
    )
    return figura


def comparar_horizonte_test(serie, referencia):
    codigo = serie["unique_id"].iloc[0]
    test = serie.loc[serie["periodo"].eq("Test"), ["unique_id", "ds", "y_real", "y_pred"]]
    dummy = referencia.loc[referencia["unique_id"].eq(codigo)]
    datos = test.merge(dummy, on=["unique_id", "ds"], how="outer", validate="one_to_one")
    if datos.empty or datos.isna().any().any() or not datos["y_real"].eq(datos["y_real_dummy"]).all():
        raise ValueError("La serie mensual y el promedio histórico no cubren el mismo test.")

    modelo = serie["best_model"].iloc[0]
    reales = datos[["unique_id", "y_real"]].rename(columns={"y_real": "y"})
    return (
        calcular_metricas(reales.assign(modelo=modelo, y_pred=datos["y_pred"])).iloc[0],
        calcular_metricas(
            reales.assign(modelo=NOMBRE_MODELO_DUMMY, y_pred=datos[NOMBRE_MODELO_DUMMY])
        ).iloc[0],
        datos[NOMBRE_MODELO_DUMMY].iloc[0],
    )


def formatear_cantidad(valor):
    return f"{valor:,.2f}".translate(str.maketrans(",.", ".,"))


def formatear_valor_ficha(valor):
    if pd.isna(valor):
        return "—"
    if isinstance(valor, Real) and not isinstance(valor, bool):
        if isinf(valor):
            return "Infinito" if valor > 0 else "−Infinito"
        return formatear_cantidad(valor).rstrip("0").rstrip(",")
    return str(valor)


def fechas_cobertura_articulo(articulo):
    meses = sorted(col for col in articulo.index if re.fullmatch(r"forecast_\d{4}_\d{2}", col))
    cobertura = articulo.get(COLUMNA_COBERTURA)
    if pd.notna(cobertura):
        meses = meses[:int(cobertura)]
    else:
        meses = [mes for mes in meses if pd.notna(articulo[mes])]
    return pd.to_datetime([mes.removeprefix("forecast_") for mes in meses], format="%Y_%m")


def mostrar_kpis_articulo(serie, promedio_train, articulo):
    meses_dummy = serie.loc[serie["periodo"].eq("Entrenamiento"), "ds"].sort_values().tail(VENTANA_DUMMY)
    test = serie.loc[serie["periodo"].eq("Test")]
    meses_test = test["ds"]
    periodo_dummy = (
        f"{len(meses_dummy)} meses de entrenamiento · {meses_dummy.min():%m/%Y} a {meses_dummy.max():%m/%Y}"
        if not meses_dummy.empty else "Entrenamiento"
    )
    periodo_test = (
        f"{len(meses_test)} meses de test · {meses_test.min():%m/%Y} a {meses_test.max():%m/%Y}"
        if not meses_test.empty else "Test"
    )
    totales_test = test[["y_real", "y_pred"]].sum(skipna=False, min_count=1)
    total_real, total_pronosticado = [formatear_cantidad(valor) if pd.notna(valor) else "—" for valor in totales_test]
    fechas = fechas_cobertura_articulo(articulo)
    cobertura = articulo.get(COLUMNA_COBERTURA)
    detalle_horizonte = (
        f"Cobertura objetivo: {int(cobertura)} meses"
        if pd.notna(cobertura) else f"Horizonte publicado: {len(fechas)} meses"
    )
    horizonte = (
        f"{detalle_horizonte} · {fechas.min():%m/%Y} a {fechas.max():%m/%Y}"
        if len(fechas) else detalle_horizonte
    )
    demanda_total = pd.to_numeric(articulo.get("demanda_proyectada"), errors="coerce")
    demanda = formatear_cantidad(demanda_total) if pd.notna(demanda_total) else "—"
    valor_dummy = f"{formatear_cantidad(promedio_train)} / mes" if promedio_train is not None else "—"
    altura_tarjetas = 152
    columna_dummy, columna_test, columna_demanda = st.columns(3)
    mostrar_fila_kpis(
        [(NOMBRE_MODELO_DUMMY, valor_dummy, COLOR_DUMMY, COLOR_HISTORICO, "#000000")],
        subtitulos=[periodo_dummy], altura=altura_tarjetas, columnas=[columna_dummy],
    )
    columna_test.markdown(
        f'<div title="{escape(periodo_test)}" style="display:grid;grid-template-rows:repeat(2,minmax(min-content,1fr));'
        f'height:{altura_tarjetas}px;box-sizing:border-box;border:1px solid #9BB9C8;'
        'border-radius:14px;overflow:auto;margin-bottom:12px;">'
        '<div style="background:#E5F5EB;color:#185039;padding:10px 16px;">'
        '<div style="font-size:0.85rem;font-weight:600;">Demanda real acumulada en test</div>'
        f'<div style="font-size:clamp(1.15rem,2.1vw,1.65rem);font-weight:700;">{escape(total_real)}</div>'
        '</div>'
        '<div style="background:#DCEBFF;color:#16476D;padding:10px 16px;">'
        '<div style="font-size:0.85rem;font-weight:600;">Demanda pronosticada en test</div>'
        f'<div style="font-size:clamp(1.15rem,2.1vw,1.65rem);font-weight:700;">{escape(total_pronosticado)}</div>'
        '</div></div>',
        unsafe_allow_html=True,
    )
    mostrar_fila_kpis(
        [("Demanda proyectada", demanda, "#F0E5FF", COLOR_MODELO_GANADOR, "#492772")],
        subtitulos=[horizonte], altura=altura_tarjetas, columnas=[columna_demanda],
    )


def mostrar_compra_articulo(articulo):
    demanda_total, stock_disponible, pedido = pd.to_numeric(
        articulo.reindex(["demanda_proyectada", "Stock disponible proyectado", "compra_sugerida"]),
        errors="coerce",
    )
    compra = formatear_cantidad(pedido) if pd.notna(pedido) else "—"
    calculo = "Pedido del informe de Compras"
    if pd.notna(demanda_total) and pd.notna(stock_disponible):
        faltante = demanda_total - stock_disponible
        demanda = formatear_cantidad(demanda_total)
        stock = formatear_cantidad(stock_disponible)
        stock_en_resta = f"({stock})" if stock_disponible < 0 else stock
        calculo = f"Demanda − stock: {demanda} − {stock_en_resta} = {formatear_cantidad(faltante)}"
        if faltante < 0 and pedido == 0:
            calculo += " · mínimo de pedido: 0"
        elif faltante > 0 and pedido == ceil(faltante) and pedido != faltante:
            calculo += f" · redondeado a {compra}"

    mostrar_fila_kpis(
        [("Compra sugerida", compra, "#E5F5EB", COLOR_REAL_TEST, "#185039")],
        subtitulos=[calculo],
    )


def mostrar_comparacion_test(ganador, dummy, comparacion_error):
    st.subheader("Demanda acumulada en test")
    totales = [ganador["y_real"], ganador["y_pred"], dummy["y_pred"]]
    etiquetas = ["Demanda real", "Modelo ganador", NOMBRE_MODELO_DUMMY]
    figura = go.Figure(go.Bar(
        x=totales, y=etiquetas, orientation="h",
        marker_color=[COLOR_REAL_TEST, COLOR_PRONOSTICO_TEST, COLOR_DUMMY],
        marker_line_color="#778399", marker_line_width=[0, 0, 1],
        text=[formatear_cantidad(total) for total in totales], textposition="outside", cliponaxis=False,
        customdata=["Venta observada", ganador["modelo"], dummy["modelo"]],
        hovertemplate="%{y}<br>%{customdata}<br>Total del test: %{text}<extra></extra>",
    ))
    figura.update_layout(
        xaxis={"title": "Cantidad acumulada", "range": [0, max(1, max(totales) * 1.2)]},
        yaxis={"autorange": "reversed"}, height=250,
        margin={"l": 0, "r": 25, "t": 15, "b": 10},
    )
    barras, resultado = st.columns([3, 2], gap="medium")
    with barras:
        st.plotly_chart(figura, use_container_width=True)
    with resultado, st.container(border=True):
        diferencia, porcentaje = comparacion_error
        direccion = "menos de error" if diferencia > 0 else "más de error" if diferencia < 0 else "de diferencia"
        magnitud = formatear_cantidad(abs(diferencia))
        st.markdown(f"**:{'red' if diferencia < 0 else 'blue'}[{magnitud} unidades {direccion}]**")
        if porcentaje is None:
            st.caption("Porcentaje no aplicable: el error del dummy fue cero.")
        else:
            st.caption(f"{formatear_cantidad(porcentaje)} % del error del dummy en test.")

        for etiqueta, metricas in zip(etiquetas[1:], (ganador, dummy)):
            error = formatear_cantidad(metricas[COLUMNA_BIAS_ABSOLUTO])
            pct = metricas["error_horizonte_pct"]
            porcentaje_real = f"{formatear_cantidad(pct)} % de la demanda real" if pd.notna(pct) else "Sin porcentaje (demanda real cero)"
            st.markdown(f"**{etiqueta}** · {error} unidades de error")
            st.caption(f"{DIRECCIONES_ERROR[metricas['sesgo']]} · {porcentaje_real}.")


def mostrar_ranking_articulo(codigo, modelo):
    with st.expander("Ver desempeño de todos los modelos"):
        try:
            ranking = leer_ranking_articulos(RUTA_RANKING_MODELOS.read_bytes())
        except (OSError, ValueError, BadZipFile, InvalidFileException):
            st.warning("El ranking consolidado del Pipeline 05 no está disponible.")
            return

        ranking = ranking.loc[ranking["unique_id"].eq(codigo)].copy().reset_index(drop=True)
        seleccionado = ranking["es_modelo_seleccionado"].eq(True)
        if ranking.loc[seleccionado, "modelo"].tolist() != [modelo]:
            st.warning("El ranking y la serie mensual no tienen el mismo modelo ganador para este artículo.")
            return

        referencia = ranking["modelo"].eq(NOMBRE_MODELO_DUMMY)
        ranking["Rol"] = ""
        ranking.loc[referencia, "Rol"] = "Referencia"
        ranking.loc[seleccionado, "Rol"] = "Ganador"
        ranking.loc[seleccionado & referencia, "Rol"] = "Ganador y referencia"
        ranking["Posición"] = ranking.index + 1
        ranking["sesgo"] = ranking["sesgo"].map(DIRECCIONES_ERROR)
        etiquetas = {
            "Posición": "Posición", "modelo": "Modelo", "Rol": "Rol",
            "y_pred": "Pronóstico acumulado", COLUMNA_BIAS_ABSOLUTO: "Error acumulado",
            "error_horizonte_pct": "Error (%)", "sesgo": "Dirección",
            "WAPE_ranking": "WAPE de desempate (%)",
        }
        tabla = ranking[list(etiquetas)].rename(columns=etiquetas)
        estilos = {
            "Ganador": "background-color:#DCEBFF;color:#16476D;font-weight:bold;",
            "Ganador y referencia": "background-color:#DCEBFF;color:#16476D;font-weight:bold;",
            "Referencia": "background-color:#EEF2F7;color:#334155;",
        }
        st.dataframe(tabla.style.map(estilos.get, subset=["Rol"]), hide_index=True, width="stretch", column_config={
            columna: st.column_config.NumberColumn(format="%.2f")
            for columna in ("Pronóstico acumulado", "Error acumulado", "Error (%)", "WAPE de desempate (%)")
        })
        st.caption("Orden oficial del Pipeline 05. El error acumulado decide primero y WAPE resuelve el primer empate. De LightGBM participa el enfoque ganador global.")


def mostrar_diferencias_notas_credito(serie, articulo):
    indicador = articulo.get(ETIQUETA_DIFERENCIA_NOTA)
    if pd.isna(indicador) or not indicador or COLUMNA_DIFERENCIA_NOTA not in serie:
        return

    meses_marcados = serie[COLUMNA_DIFERENCIA_NOTA].eq(True)
    tabla = serie.loc[
        meses_marcados & serie["periodo"].isin(["Entrenamiento", "Test"]),
        ["ds", "periodo", "y_real"],
    ].sort_values("ds").copy()
    tabla["Venta neta de Compras"] = pd.to_numeric(
        tabla["ds"].map(lambda fecha: articulo.get(f"{MESES[fecha.month - 1][1]}_{fecha.year}")),
        errors="coerce",
    )
    tabla = tabla.dropna(subset=["Venta neta de Compras", "y_real"])
    tabla["Diferencia"] = tabla["y_real"] - tabla["Venta neta de Compras"]
    tabla = tabla.loc[tabla["Diferencia"].abs().gt(1e-9)].copy()
    if tabla.empty:
        return

    tabla["Mes"] = tabla["ds"].dt.strftime("%Y-%m")
    tabla = tabla.rename(columns={"periodo": "Período", "y_real": "Venta real del modelo"})
    with st.expander("Diferencias por nota de crédito"):
        fig = go.Figure()
        for columna, color in (
            ("Venta neta de Compras", "#F59A53"),
            ("Venta real del modelo", COLOR_REAL_TEST),
        ):
            fig.add_bar(x=tabla["Mes"], y=tabla[columna], name=columna, marker_color=color)
        fig.update_layout(barmode="group", yaxis_title="Unidades", xaxis_type="category")
        st.plotly_chart(fig, width="stretch")
        st.dataframe(
            tabla[["Mes", "Período", "Venta neta de Compras", "Venta real del modelo", "Diferencia"]],
            hide_index=True, width="stretch",
            column_config={
                "Diferencia": st.column_config.NumberColumn(
                    format="%+.2f", help="Venta real del modelo menos venta neta de Compras.",
                ),
            },
        )


def mostrar_desempeno_articulo(serie, codigo, articulo):
    st.badge(f"Modelo ganador · {serie['best_model'].iloc[0]}", color="blue")
    comparacion_error = None
    try:
        referencia = leer_referencia_dummy(RUTA_EVALUACION_MENSUAL.read_bytes())
        ganador, dummy, promedio_train = comparar_horizonte_test(serie, referencia)
    except (OSError, ValueError, BadZipFile, InvalidFileException):
        promedio_train = None
    else:
        error_dummy = dummy["bias_total_abs_periodo_evaluacion"]
        diferencia = round(error_dummy - ganador["bias_total_abs_periodo_evaluacion"], 2)
        porcentaje = 100 * abs(diferencia) / error_dummy if error_dummy > 0 else None
        comparacion_error = diferencia, porcentaje
    mostrar_kpis_articulo(serie, promedio_train, articulo)
    fechas = fechas_cobertura_articulo(articulo)
    serie_visible = serie.loc[serie["periodo"].ne("Forecast futuro")]
    if len(fechas):
        futuro = pd.DataFrame({
            "ds": fechas + pd.offsets.MonthEnd(0),
            "y_pred": [articulo.get(fecha.strftime("forecast_%Y_%m")) for fecha in fechas],
            "best_model": serie["best_model"].iloc[0],
            "periodo": "Forecast futuro",
        })
        serie_visible = pd.concat([serie_visible, futuro], ignore_index=True)
    st.plotly_chart(graficar_serie_articulo(serie_visible, codigo, promedio_train), use_container_width=True)
    mostrar_diferencias_notas_credito(serie, articulo)
    if promedio_train is None:
        st.warning("No se pudo comparar el horizonte con el promedio histórico. Verifica los Excel de la corrida del Pipeline 05.")
    else:
        mostrar_comparacion_test(ganador, dummy, comparacion_error)


def mostrar_analisis_articulo(datos):
    catalogo = datos.dropna(subset=["Código de artículo"]).set_index("Código de artículo")
    descripciones = catalogo["Descripción del artículo"].fillna("").to_dict()
    codigo = st.selectbox(
        "Buscar por código o descripción", sorted(descripciones), index=None,
        format_func=lambda valor: f"{valor} · {descripciones[valor]}",
        placeholder="Selecciona un artículo", key="analisis_codigo_articulo",
    )
    if codigo is None:
        return

    articulo = catalogo.loc[codigo]
    segmento = str(articulo[SEGMENTO]) if pd.notna(articulo[SEGMENTO]) else ""
    metodologia = ETIQUETAS_ABASTECIMIENTO.get(segmento, segmento or None)
    modelo = articulo.get("best_model")
    st.subheader(f"{codigo} · {descripciones[codigo]}")
    if segmento == "por_forecast_automatico":
        try:
            series = leer_serie_mensual(RUTA_SERIE_MENSUAL.read_bytes())
        except FileNotFoundError:
            st.warning("El artículo aplica a forecast automático. Ejecuta el Pipeline 05 para generar su serie mensual.")
        except (OSError, ValueError, BadZipFile, InvalidFileException):
            st.warning("El Excel de series mensuales del Pipeline 05 no está disponible en este momento.")
        else:
            serie = series.loc[series["unique_id"].eq(codigo)].sort_values("ds")
            if serie.empty:
                st.warning("El artículo aplica a forecast automático, pero no aparece en la serie mensual exportada por el Pipeline 05.")
            else:
                modelo = serie["best_model"].iloc[0]
                mostrar_desempeno_articulo(serie, codigo, articulo)
                mostrar_ranking_articulo(codigo, modelo)
    else:
        detalle = f" Su metodología es {metodologia}." if pd.notna(metodologia) else ""
        st.info(f"Este artículo no pertenece al forecast automático.{detalle}")

    ficha = articulo.copy()
    ficha["Código de artículo"] = codigo
    ficha[SEGMENTO] = metodologia
    ficha["best_model"] = modelo
    diferencia_por_nota = articulo.get(ETIQUETA_DIFERENCIA_NOTA)
    if pd.notna(diferencia_por_nota):
        ficha[ETIQUETA_DIFERENCIA_NOTA] = "Sí" if diferencia_por_nota else "No"
    cobertura = articulo.get(COLUMNA_COBERTURA)
    if segmento == "por_forecast_automatico":
        calculo_maximo = "Demanda proyectada para la cobertura objetivo"
        if pd.notna(cobertura):
            calculo_maximo = f"Demanda proyectada para {formatear_valor_ficha(cobertura)} meses de cobertura"
    else:
        calculo_maximo = "Promedio mensual de 24 meses × meses objetivo de cobertura"
        if pd.notna(cobertura):
            calculo_maximo = f"Promedio mensual de 24 meses × {formatear_valor_ficha(cobertura)} meses de cobertura"
    ficha["calculo_stock_maximo"] = calculo_maximo
    columnas_ficha = list(COLUMNAS_FICHA_ARTICULO)
    if segmento == "por_forecast_automatico":
        columnas_ficha = [col for col in columnas_ficha
                          if col not in ("demanda_proyectada", "Stock disponible proyectado", "compra_sugerida")]
    ficha = ficha.reindex(columnas_ficha).rename(index=COLUMNAS_FICHA_ARTICULO)
    st.subheader("Ficha del artículo")
    st.dataframe(
        ficha.map(formatear_valor_ficha).rename_axis("Campo").reset_index(name="Valor"),
        use_container_width=True, hide_index=True,
    )
    if segmento == "por_forecast_automatico":
        mostrar_compra_articulo(articulo)


def nombres_fabricante(datos):
    return datos[FABRICANTE].astype("string").str.strip().replace("", pd.NA).fillna(
        "Sin fabricante"
    )


def mostrar_fila_kpis(tarjetas, subtitulos=None, ayudas=None, altura=None, columnas=None):
    textos_secundarios = subtitulos or [""] * len(tarjetas)
    textos_ayuda = ayudas or [""] * len(tarjetas)
    estilo_altura = (
        f"height:{altura}px;box-sizing:border-box;overflow-y:auto;"
        if altura is not None else "min-height:108px;"
    )
    for columna, (titulo, valor, fondo, borde, color_texto), subtitulo, ayuda in zip(
        st.columns(len(tarjetas)) if columnas is None else columnas,
        tarjetas, textos_secundarios, textos_ayuda
    ):
        texto_valor = f"{valor:,}" if isinstance(valor, int) else str(valor)
        texto_secundario = (
            f'<div style="font-size:0.8rem;margin-top:8px;">{escape(subtitulo)}</div>'
            if subtitulo else ""
        )
        atributo_ayuda = f' title="{escape(ayuda)}"' if ayuda else ""
        contraste_texto = (
            "text-shadow:0 1px 2px #122B1E,0 0 2px #122B1E;"
            if fondo.startswith("linear-gradient(") else ""
        )
        columna.markdown(
            f'<div{atributo_ayuda} style="background:{fondo};border:1px solid {borde};border-radius:14px;'
            f'padding:14px 16px;{estilo_altura}color:{color_texto};{contraste_texto}margin-bottom:12px;">'
            f'<div style="font-size:0.9rem;font-weight:600;">{escape(titulo)}</div>'
            '<div style="font-size:clamp(1.25rem,2.3vw,1.85rem);font-weight:700;'
            f'line-height:1.2;margin-top:8px;overflow-wrap:anywhere;">{escape(texto_valor)}</div>'
            f'{texto_secundario}'
            '</div>',
            unsafe_allow_html=True,
        )


def preparar_prioridad(datos):
    clasificacion = datos[REORDEN].astype("string").str.strip()
    clasificacion = clasificacion.where(clasificacion.isin(COLORES_REORDEN), "Sin clasificar")
    tabla = pd.crosstab(nombres_fabricante(datos), clasificacion).reindex(
        columns=list(COLORES_REORDEN), fill_value=0,
    )
    global_reorden = tabla.sum().rename_axis("Clasificación").reset_index(name="Artículos")
    columnas_visibles = list(dict.fromkeys([*CRITERIOS_PRIORIDAD, *COLORES_REORDEN]))
    resumen = tabla[columnas_visibles].rename_axis(FABRICANTE).reset_index().sort_values(
        [*CRITERIOS_PRIORIDAD, FABRICANTE], ascending=[False, False, False, True],
    )
    return resumen, global_reorden


def conteos(serie):
    return serie.fillna("Sin clasificar").value_counts().rename_axis(
        "Clasificación"
    ).reset_index(name="Artículos")


def mostrar_pastel(serie, colores=None):
    if serie.empty:
        st.info("Sin datos disponibles.")
        return
    figura = px.pie(conteos(serie), names="Clasificación", values="Artículos",
                    hole=0.45,
                    color="Clasificación" if colores else None, color_discrete_map=colores)
    st.plotly_chart(figura, use_container_width=True)


def valores_filtros_exportacion(datos):
    valores = datos.reindex(columns=list(FILTROS_EXPORTACION)).astype("string")
    valores = valores.apply(lambda columna: columna.str.strip().replace("", pd.NA))
    valores[FABRICANTE] = nombres_fabricante(datos)
    return valores


def mascara_filtros_exportacion(valores, filtros):
    mascara = pd.Series(True, index=valores.index)
    for columna, seleccion in filtros:
        if seleccion:
            mascara &= valores[columna].isin(seleccion)
    return mascara


@st.cache_data(show_spinner=False, max_entries=16)
def excel_filtrado(contenido, filtros):
    datos = leer_excel(contenido)
    filtrado = datos.loc[mascara_filtros_exportacion(valores_filtros_exportacion(datos), filtros)]
    grupos = grupos_columnas_compras(filtrado.columns)
    with TemporaryDirectory() as directorio:
        ruta = Path(directorio) / "reporte_compras_filtrado.xlsx"
        exportar_excel_compras(filtrado, grupos, ruta)
        return ruta.read_bytes()


def mostrar_exportacion_compras(datos, contenido, nombre_archivo):
    st.subheader("Exportar Excel de Compras")
    todos = st.checkbox(
        "Exportar todos los artículos", value=True, key="exportar_todos_articulos",
        help="Desmarca esta opción para acotar la descarga por uno o varios filtros.",
    )
    valores = valores_filtros_exportacion(datos)
    opciones_base = {columna: set(valores[columna].dropna()) for columna in FILTROS_EXPORTACION}
    seleccion_actual = {}
    for columna, clave in FILTROS_EXPORTACION.items():
        anterior = st.session_state.get(clave, [])
        seleccion_actual[columna] = [valor for valor in anterior if valor in opciones_base[columna]]
        if seleccion_actual[columna] != anterior:
            st.session_state[clave] = seleccion_actual[columna]

    filtros = []
    contenedores = [*st.columns(2), *st.columns(2)]
    for (columna, clave), contenedor in zip(FILTROS_EXPORTACION.items(), contenedores):
        opciones = opciones_base[columna]
        if not todos:
            otros = ((campo, seleccion) for campo, seleccion in seleccion_actual.items() if campo != columna)
            compatibles = valores.loc[mascara_filtros_exportacion(valores, otros), columna].dropna()
            opciones = set(compatibles) | set(seleccion_actual[columna])
        seleccion = contenedor.multiselect(
            columna, sorted(opciones, key=str.casefold),
            key=clave, disabled=todos, placeholder="Sin filtro",
        )
        if not todos and seleccion:
            filtros.append((columna, tuple(sorted(seleccion))))

    vista = datos.loc[mascara_filtros_exportacion(valores, filtros)]
    st.caption(f"{len(vista):,} de {len(datos):,} artículos incluidos en la descarga")
    st.dataframe(vista.head(30), hide_index=True, width="stretch")
    if vista.empty:
        st.info("Ningún artículo coincide con los filtros seleccionados.")
    elif filtros:
        try:
            descarga = excel_filtrado(contenido, tuple(filtros))
        except (OSError, ValueError) as error:
            st.error(f"No se pudo generar el Excel filtrado: {error}")
        else:
            st.download_button("Descargar Excel filtrado", descarga, "reporte_compras_filtrado.xlsx", MIME_EXCEL)
    else:
        st.download_button("Descargar Excel completo", contenido, nombre_archivo, MIME_EXCEL)


@st.cache_data(show_spinner=False, max_entries=4)
def excel_alcance(contenido):
    detalle = leer_excel(contenido)[list(COLUMNAS_EXCEL_ALCANCE)].rename(
        columns=COLUMNAS_EXCEL_ALCANCE
    )
    salida = BytesIO()
    with pd.ExcelWriter(salida, engine="openpyxl") as escritor:
        detalle.to_excel(
            escritor, sheet_name="Alcance de inventarios", index=False,
            freeze_panes=(1, 0), inf_rep="Infinito",
        )
        hoja = escritor.sheets["Alcance de inventarios"]
        hoja.auto_filter.ref = hoja.dimensions
        formatos = {MONTO_INVENTARIO: '"$"#,##0', "Alcance de inventario en meses": "#,##0.00"}
        for nombre, formato in formatos.items():
            columna = detalle.columns.get_loc(nombre) + 1
            for (celda,) in hoja.iter_rows(min_row=2, min_col=columna, max_col=columna):
                celda.number_format = formato
    return salida.getvalue()


def mostrar_actualizacion():
    st.subheader("Actualización de datos")
    incluir_render = st.checkbox(
        "Publicar también en Render", value=True,
        help="Desactiva esta opción para actualizar solo el informe de Compras.",
    )
    texto_boton = "Ejecutar los siete pipelines" if incluir_render else "Ejecutar los seis pipelines"
    if st.button(texto_boton, type="primary", use_container_width=True, key="ejecutar_pipeline_maestro"):
        nombres = (
            "Preparación de datos",
            "Filtro y segmentación",
            "Análisis exploratorio",
            "Clustering",
            "Pronóstico",
            "Informe de Compras",
        )
        comando = [sys.executable, "-u", str(PROJECT_ROOT / "scripts" / "run_master.py")]
        if incluir_render:
            nombres += ("Publicación de Compras en Render",)
        else:
            comando.append("--sin-render")
        with st.status("Ejecutando el pipeline maestro…", expanded=True) as panel:
            filas = [st.empty() for _ in nombres]
            paso_activo = None
            mensaje_error = "Revisa el registro de ejecución del maestro."
            try:
                with subprocess.Popen(
                    comando,
                    cwd=PROJECT_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                ) as proceso:
                    for linea in proceso.stdout:
                        evento = re.match(r"^Paso (completado )?(\d+)/(\d+)(?:\s|$)", linea)
                        if evento:
                            completado, numero, total = evento.groups()
                            indice = int(numero) - 1
                            etiqueta = f"{numero}/{total} · {nombres[indice]}"
                            estado_paso = "✅ Finalizado" if completado else "⏳ En proceso"
                            filas[indice].markdown(f"{estado_paso} · {etiqueta}")
                            paso_activo = None if completado else (indice, etiqueta)
                        elif linea.strip() == "Ya hay una ejecución del maestro en curso.":
                            mensaje_error = "El maestro ya está en ejecución o tiene un bloqueo pendiente."
                    codigo = proceso.wait()
            except OSError:
                mensaje_error = "Windows no pudo iniciar o ejecutar el maestro."
                codigo = 1

            if codigo:
                if paso_activo is not None:
                    indice, etiqueta = paso_activo
                    filas[indice].markdown(f"❌ Falló · {etiqueta}")
                if incluir_render and paso_activo is not None and paso_activo[0] == len(nombres) - 1:
                    st.warning("El informe de Compras está disponible. Revisa el error del paso 07 en el registro del maestro.")
                    panel.update(label="Informe actualizado. Falló la publicación en Render", state="error")
                else:
                    st.error(mensaje_error)
                    panel.update(label="La actualización falló", state="error")
            else:
                etiqueta_final = "Informe y Render actualizados" if incluir_render else "Informe actualizado"
                panel.update(label=etiqueta_final, state="complete")
    elif RUTA_ESTADO.is_file():
        try:
            estado = json.loads(RUTA_ESTADO.read_text(encoding="utf-8"))
            st.caption(f"{estado.get('estado', '')} · {estado.get('fecha', '')}")
            st.caption(estado.get("mensaje", ""))
        except (ValueError, OSError):
            st.caption("Estado de ejecución no disponible.")

    if RUTA_LOG.is_file():
        st.caption(f"Registro local: {RUTA_LOG.name}")


def guardar_excel_fabricantes(contenido, parametros_cobertura=None):
    """Reemplazar el archivo con el mismo bloqueo que usa el maestro."""
    RUTA_BLOQUEO.parent.mkdir(parents=True, exist_ok=True)
    bloqueo = RUTA_BLOQUEO.open("x")
    try:
        with bloqueo, TemporaryDirectory(dir=RUTA_FABRICANTES.parent) as directorio:
            carpeta = Path(directorio)
            temporal = carpeta / RUTA_FABRICANTES.name
            temporal.write_bytes(contenido)
            archivos = [(temporal, RUTA_FABRICANTES)]
            if parametros_cobertura is not None:
                reporte = carpeta / RUTA_REPORTE.name
                reporte_panel = carpeta / "reporte_panel.xlsx"
                recalcular_reporte_cobertura(parametros_cobertura, reporte)
                shutil.copy2(reporte, reporte_panel)
                archivos += [(reporte, RUTA_REPORTE), (reporte_panel, RUTA_P06)]

            respaldos = {}
            for i, (_, destino) in enumerate(archivos):
                anterior = carpeta / f"respaldo_{i}.xlsx"
                if destino.is_file():
                    shutil.copy2(destino, anterior)
                    respaldos[destino] = anterior

            if RUTA_FABRICANTES.is_file():
                respaldo = RUTA_FABRICANTES.with_suffix(".anterior.xlsx")
                respaldo_temporal = carpeta / respaldo.name
                shutil.copy2(respaldos[RUTA_FABRICANTES], respaldo_temporal)
                respaldo_temporal.replace(respaldo)

            reemplazados = []
            try:
                for archivo, destino in archivos:
                    archivo.replace(destino)
                    reemplazados.append(destino)
            except OSError:
                for destino in reversed(reemplazados):
                    if destino in respaldos:
                        respaldos[destino].replace(destino)
                    else:
                        destino.unlink()
                raise
    finally:
        RUTA_BLOQUEO.unlink()


@st.cache_data(show_spinner=False, max_entries=4)
def simular_pedidos_cobertura(parametros, version_base):
    """La versión de los archivos de entrada invalida la simulación almacenada."""
    reporte, _ = calcular_reporte_cobertura(parametros)
    return reporte[["Código de artículo", FABRICANTE, "compra_sugerida"]]


def mostrar_vista_previa_cobertura(vigentes, propuestos):
    def cobertura_por_marca(parametros):
        marca = parametros["marca_fabricante"].astype("string").str.strip().str.upper()
        return pd.to_numeric(parametros[COLUMNA_COBERTURA], errors="coerce").set_axis(marca)

    cambios = pd.concat(
        [cobertura_por_marca(vigentes), cobertura_por_marca(propuestos)],
        axis=1, keys=["Meses vigentes", "Meses propuestos"],
    )
    cambios = cambios.loc[cambios["Meses vigentes"].fillna(-1).ne(cambios["Meses propuestos"].fillna(-1))]
    if cambios.empty:
        st.caption("La cobertura propuesta coincide con los parámetros vigentes.")
        return

    cambios = cambios.sort_index().rename_axis(FABRICANTE)
    st.markdown("**Vista previa del cambio de cobertura**")
    columna_impacto = "Artículos con cambio de compra"
    cambios[columna_impacto] = pd.Series(pd.NA, index=cambios.index, dtype="Int64")
    try:
        if RUTA_BLOQUEO.is_file():
            raise ValueError("Hay una actualización en curso. Espera a que termine para comparar la compra sugerida.")
        ruta = RUTA_P06 if RUTA_P06.is_file() else RUTA_REPORTE
        columnas = ["Código de artículo", "compra_sugerida"]
        actual = leer_excel(ruta.read_bytes())[columnas]
        version = tuple(
            (estado.st_mtime_ns, estado.st_size) for estado in (p.stat() for p in RUTAS_BASE_COBERTURA)
        )
        with st.spinner("Calculando el impacto en la compra sugerida…"):
            simulado = simular_pedidos_cobertura(propuestos, version)
        comparacion = simulado.merge(
            actual, on="Código de artículo", how="outer", suffixes=("_nueva", "_vigente"),
            validate="one_to_one",
        )
        pedidos = comparacion[["compra_sugerida_nueva", "compra_sugerida_vigente"]]
        if pedidos.isna().any().any():
            raise ValueError("El catálogo de la simulación y el del informe de Compras publicado no coinciden.")
        marca = comparacion[FABRICANTE].astype("string").str.strip().str.upper()
        cambio_compra = comparacion["compra_sugerida_nueva"].ne(comparacion["compra_sugerida_vigente"])
        conteo = cambio_compra.groupby(marca).sum()
        cambios[columna_impacto] = conteo.reindex(cambios.index, fill_value=0).astype("Int64")
    except FileNotFoundError:
        st.warning("Faltan archivos de la corrida vigente para simular la compra sugerida.")
    except (OSError, ValueError, KeyError, BadZipFile, InvalidFileException) as error:
        st.warning(f"No se pudo estimar el impacto en la compra sugerida. {error}")
    else:
        total = int(cambios[columna_impacto].sum())
        st.caption(f"Artículos cuya cantidad sugerida cambiaría frente al informe publicado: {total:,}.")
    st.dataframe(cambios.reset_index(), hide_index=True, width="stretch")


def mostrar_parametros_fabricantes():
    st.subheader("Parámetros de fabricantes")
    archivo = st.file_uploader("Cargar Excel de fabricantes", type=["xlsx"])
    if archivo is not None:
        contenido = archivo.getvalue()
        try:
            parametros, errores = validar_excel_fabricantes(contenido)
        except (OSError, ValueError, BadZipFile, InvalidFileException):
            st.error("No se pudo leer el archivo. Carga un Excel .xlsx válido.")
        else:
            if errores:
                st.error("La validación encontró errores. Corrige el Excel antes de guardarlo.")
                for error in errores:
                    st.write(f"• {error}")
            else:
                activos = set(obtener_fabricantes_considerados(parametros))
                st.success(
                    f"Validación correcta · {len(parametros):,} fabricantes · {len(activos):,} activos."
                )
                if RUTA_FABRICANTES.is_file():
                    try:
                        vigentes = cargar_fabricantes_parametrizados(RUTA_FABRICANTES)
                    except (OSError, ValueError, BadZipFile, InvalidFileException):
                        st.caption("No se pudo comparar la carga con los parámetros vigentes.")
                    else:
                        activos_vigentes = set(obtener_fabricantes_considerados(vigentes))
                        st.caption(
                            f"Respecto al archivo vigente: {len(activos - activos_vigentes):,} activaciones "
                            f"y {len(activos_vigentes - activos):,} desactivaciones."
                        )
                        mostrar_vista_previa_cobertura(vigentes, parametros)
                recalcular = st.button(
                    "Guardar y recalcular cobertura", type="primary",
                    help="Usa los pronósticos y el inventario guardados cuando solo cambia la cobertura.",
                )
                guardar = st.button("Guardar parámetros y sobrescribir el Excel vigente")
                if recalcular or guardar:
                    try:
                        with st.spinner("Actualizando el informe de Compras…" if recalcular else "Guardando parámetros…"):
                            guardar_excel_fabricantes(contenido, parametros if recalcular else None)
                    except FileExistsError:
                        st.error("La ejecución del maestro está bloqueada. No se sobrescribió el Excel.")
                    except OSError as error:
                        st.error(f"No se pudo sobrescribir el Excel: {error}")
                    except (ValueError, BadZipFile, InvalidFileException) as error:
                        st.error(f"No se pudo recalcular la cobertura: {error}")
                    else:
                        st.success(f"{RUTA_FABRICANTES.name} se sobrescribió exitosamente.")
                        if recalcular:
                            st.success("Coberturas e informe de Compras actualizados con el inventario y los pronósticos guardados.")
                        else:
                            st.info("Pulsa el botón de ejecución para usar los nuevos parámetros.")

    if RUTA_FABRICANTES.is_file():
        st.download_button(
            "Descargar parámetros vigentes", RUTA_FABRICANTES.read_bytes(),
            RUTA_FABRICANTES.name, MIME_EXCEL,
        )


def mostrar_chatbot():
    if "chat_session_id" not in st.session_state:
        st.session_state.chat_session_id = str(uuid4())
        st.session_state.chat_mensajes = []
    st.session_state.setdefault("chat_abierto", False)
    mensajes = st.session_state.chat_mensajes

    with st.container():
        st.markdown(
            """
            <span id="reabastinaitor-chat" hidden></span>
            <style>
            :is(.element-container, [data-testid="stElementContainer"]):has(#reabastinaitor-chat) {
                display: none;
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat) {
                --chat-diametro: 7.5rem;
                position: fixed;
                bottom: max(1rem, env(safe-area-inset-bottom));
                right: max(1rem, env(safe-area-inset-right));
                width: max-content;
                z-index: 1100;
                display: flex;
                flex-direction: column-reverse;
                align-items: flex-end;
                gap: .75rem;
                pointer-events: none;
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat)
                > :is(.element-container, [data-testid="stElementContainer"]):has(button) {
                width: max-content;
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat)
                > :is(.element-container, [data-testid="stElementContainer"]) button {
                position: relative;
                pointer-events: auto;
                width: var(--chat-diametro);
                height: var(--chat-diametro);
                padding: 0;
                border: 0;
                border-radius: 50%;
                background: #A855F7;
                color: #fff;
                box-shadow: 0 4px 14px #0005;
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat)
                > :is(.element-container, [data-testid="stElementContainer"]) button p {
                position: absolute;
                width: 1px;
                height: 1px;
                overflow: hidden;
                clip-path: inset(50%);
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat)
                > :is(.element-container, [data-testid="stElementContainer"]) button::before {
                content: "";
                position: absolute;
                left: 50%;
                top: 50%;
                transform: translate(-50%, -50%);
                width: 3.1rem;
                height: 2.3rem;
                border-radius: 1.5rem;
                background: #fff;
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat)
                > :is(.element-container, [data-testid="stElementContainer"]) button::after {
                content: "";
                position: absolute;
                left: 2.26rem;
                top: 4.46rem;
                border-top: .9rem solid #fff;
                border-right: .9rem solid transparent;
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat)
                > :is(.element-container, [data-testid="stElementContainer"]) button:focus-visible {
                outline: 2px solid #fff;
                outline-offset: -4px;
            }
            [data-testid="stVerticalBlock"]:has(> :is(.element-container, [data-testid="stElementContainer"]) #reabastinaitor-chat-panel) {
                width: min(var(--reabastinaitor-chat-ancho, 576px), calc(100vw - 2rem));
                max-height: calc(100dvh - var(--chat-diametro) - 2.75rem);
                overflow-y: auto;
                pointer-events: auto;
                padding: 1rem;
                border-radius: 1rem;
                background: #171321;
                border: 1px solid #a855f740;
                box-shadow: 0 8px 24px #0006;
            }
            :is(.element-container, [data-testid="stElementContainer"]):has(#reabastinaitor-chat-panel) {
                display: none;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Chat de ReabastinAItor", key="reabastinaitor_chat_boton"):
            st.session_state.chat_abierto = not st.session_state.chat_abierto
        if not st.session_state.chat_abierto:
            return

        with st.container():
            st.markdown("**Chat de ReabastinAItor**")
            with st.expander("Tamaño de la ventana"):
                st.session_state.setdefault("_chat_ancho", st.session_state.get("chat_ancho", 576))
                st.session_state.setdefault("_chat_alto", st.session_state.get("chat_alto", 390))
                ancho = st.slider("Ancho (px)", 320, 960, step=8, key="_chat_ancho")
                alto = st.slider("Altura del historial (px)", 200, 700, step=10, key="_chat_alto")
                st.session_state.chat_ancho = ancho
                st.session_state.chat_alto = alto
            st.markdown(
                '<span id="reabastinaitor-chat-panel" hidden></span>'
                f'<style>:root {{ --reabastinaitor-chat-ancho: {ancho}px; }}</style>',
                unsafe_allow_html=True,
            )
            historial = st.container(height=alto, border=False)
            for rol, contenido in mensajes:
                historial.chat_message(rol).markdown(contenido)

            pregunta = st.chat_input("Escribe tu pregunta", key="chat_reabastinaitor_pregunta")
            if pregunta and (pregunta := pregunta.strip()):
                mensajes.append(("user", pregunta))
                historial.chat_message("user").markdown(pregunta)
                with historial.chat_message("assistant"):
                    try:
                        with st.spinner("Consultando a ReabastinAItor…"):
                            resultado = consultar_webhook(pregunta, st.session_state.chat_session_id)
                            respuesta = resultado.get("respuesta") if isinstance(resultado, dict) else None
                    except requests.Timeout:
                        st.warning("El chat tardó demasiado en responder. Intenta de nuevo.")
                    except (requests.RequestException, OSError, KeyError, ValueError):
                        st.error("No se pudo obtener una respuesta del chat. Revisa la conexión con n8n.")
                    else:
                        if isinstance(respuesta, str) and respuesta.strip():
                            mensajes.append(("assistant", respuesta))
                            st.markdown(respuesta)
                        else:
                            st.error("n8n devolvió una respuesta vacía o con un formato inesperado.")


def main():
    st.set_page_config(page_title=NOMBRE_PANEL, layout="wide")
    logo = b64encode(RUTA_LOGO.read_bytes()).decode("ascii")
    st.markdown(
        '<div style="display:flex;align-items:center;justify-content:space-between;'
        'gap:16px;margin-bottom:12px;">'
        '<h1 title="Designed by Christian W. Hoppe Bellegarrigue&#10;'
        'Version 10.2 (13/12/2026)&#10;Soporte al (+503) 78595064" '
        'style="margin:0;padding:0;font-size:clamp(1.4rem,5vw,3rem);">'
        'Reabastin<span style="color:#A855F7;">AI</span>tor <span aria-hidden="true">🤖</span></h1>'
        f'<img src="data:image/png;base64,{logo}" alt="Logo de CEROSA" '
        'style="width:clamp(72px,16vw,122px);height:auto;box-sizing:border-box;'
        'padding:6px;background:#16131E;border-radius:10px;">'
        '</div>',
        unsafe_allow_html=True,
    )
    mostrar_chatbot()
    with st.sidebar:
        mostrar_actualizacion()

    inicio, metodologia, inventario, parametros, analisis = st.tabs([
        "Resumen ejecutivo", "Metodología de reabastecimiento",
        "Alcance de inventarios", "Parámetros de fabricantes", "Análisis por artículo",
    ])
    with parametros:
        mostrar_parametros_fabricantes()

    ruta = RUTA_P06 if RUTA_P06.is_file() else RUTA_REPORTE
    if not ruta.is_file():
        inicio.info("Ejecuta los pipelines para publicar el primer informe de Compras.")
        analisis.info("El análisis estará disponible cuando se publique el informe de Compras.")
        return
    try:
        contenido = ruta.read_bytes()
        datos = leer_excel(contenido)
    except (OSError, ValueError) as error:
        inicio.error(f"No se pudo leer el informe de Compras: {error}")
        return
    faltantes = COLUMNAS_PANEL - set(datos.columns)
    if faltantes:
        inicio.error(f"Faltan columnas en el informe del Pipeline 06: {', '.join(sorted(faltantes))}")
        return

    with analisis:
        mostrar_analisis_articulo(datos)

    fecha_reporte = datetime.fromtimestamp(
        ruta.stat().st_mtime, timezone(timedelta(hours=-6))
    )
    prioridad, global_reorden = preparar_prioridad(datos)
    with inicio:
        st.caption(f"Informe global · {len(datos):,} artículos · {fecha_reporte:%d/%m/%Y %H:%M}")
        por_clasificacion = global_reorden.set_index("Clasificación")["Artículos"]
        urgente, hasta_uno, hasta_dos = CRITERIOS_PRIORIDAD
        urgentes = int(por_clasificacion[urgente])
        tramos_mas_de_dos = [
            "Próximo a reorden en más de 2 y hasta 3 meses",
            "Reorden en más de 3 meses",
        ]
        mas_de_dos_meses = int(por_clasificacion[tramos_mas_de_dos].sum())
        altura_tarjetas_resumen = 132
        st.subheader("Indicadores de reorden")
        mostrar_fila_kpis([
            ("Por debajo del punto de reorden", urgentes,
             "#A12825E6", COLORES_REORDEN[urgente], "#FFFFFF"),
            ("Muy cercanos a stock mínimo", int(por_clasificacion[hasta_uno]),
             COLORES_REORDEN[hasta_uno], "#C25A19", "#1F2937"),
            ("Cercanos a stock mínimo", int(por_clasificacion[hasta_dos]),
             COLORES_REORDEN[hasta_dos], "#C79A19", "#1F2937"),
            ("Más de 2 meses hasta stock mínimo", mas_de_dos_meses,
             COLORES_REORDEN[tramos_mas_de_dos[0]], "#38834C", "#1F2937"),
        ], altura=altura_tarjetas_resumen, ayudas=[
            "Stock regular y stock puntual por debajo del punto de reorden.",
            "Más de 0 y hasta 1 mes hasta el punto de reorden.",
            "Más de 1 y hasta 2 meses hasta el punto de reorden.",
            "",
        ])
        st.divider()
        st.subheader("Semáforo global de reorden")
        st.caption(f"{urgentes:,} artículos por debajo del punto de reorden")
        orden_semaforo = [
            categoria for categoria in COLORES_REORDEN
            if categoria not in {"No aplica", "Sin clasificar"}
        ]
        datos_semaforo = global_reorden.loc[
            global_reorden["Clasificación"].isin(orden_semaforo)
        ]
        figura = px.bar(
            datos_semaforo, x="Artículos", y="Clasificación", color="Clasificación",
            color_discrete_map=COLORES_REORDEN, text="Artículos", orientation="h",
        )
        figura.update_yaxes(
            categoryorder="array", categoryarray=orden_semaforo, autorange="reversed",
        )
        figura.update_layout(showlegend=False, yaxis_title=None)
        st.plotly_chart(figura, use_container_width=True)

        principales = prioridad.head(3)[[FABRICANTE, CRITERIOS_PRIORIDAD[0]]]
        if not principales.empty:
            st.divider()
            st.subheader("Ranking de revisión por fabricante · Top 3")
            meses = pd.to_numeric(datos[MESES_REORDEN], errors="coerce")
            cercanos = nombres_fabricante(datos)[meses.gt(0) & meses.lt(1)].value_counts()
            mostrar_fila_kpis([
                (f"#{puesto} · {fabricante}", f"{urgentes:,} urgentes",
                 "#673B9BE6", "#B263FC", "#FFFFFF")
                for puesto, (fabricante, urgentes) in enumerate(
                    principales.itertuples(index=False, name=None), start=1
                )
            ], altura=altura_tarjetas_resumen, subtitulos=[
                f"{cercanos.get(fabricante, 0):,} cercanos a stock mínimo (<1 mes)"
                for fabricante in principales[FABRICANTE]
            ])

        primeros = prioridad.head(10)
        if not primeros.empty:
            de_dos_a_tres = "Próximo a reorden en más de 2 y hasta 3 meses"
            mas_de_tres = "Reorden en más de 3 meses"
            barras = pd.DataFrame({
                FABRICANTE: primeros[FABRICANTE],
                "Urgente": primeros[urgente],
                "En punto o hasta 1 mes": primeros["En punto de reorden"] + primeros[hasta_uno],
                "Más de 1 y hasta 2 meses": primeros[hasta_dos],
                "Más de 2 meses": primeros[de_dos_a_tres] + primeros[mas_de_tres],
            }).melt(id_vars=FABRICANTE, var_name="Clasificación", value_name="Artículos")
            colores = {
                "Urgente": COLORES_REORDEN[urgente],
                "En punto o hasta 1 mes": COLORES_REORDEN[hasta_uno],
                "Más de 1 y hasta 2 meses": COLORES_REORDEN[hasta_dos],
                "Más de 2 meses": COLORES_REORDEN[de_dos_a_tres],
            }
            st.divider()
            st.subheader("Reorden por fabricante · Top 10")
            figura_fabricantes = px.bar(
                barras, x=FABRICANTE, y="Artículos", color="Clasificación",
                text="Artículos", barmode="group", color_discrete_map=colores,
                category_orders={
                    FABRICANTE: primeros[FABRICANTE].tolist(),
                    "Clasificación": list(colores),
                },
            )
            figura_fabricantes.update_traces(textposition="outside", cliponaxis=False)
            figura_fabricantes.update_layout(legend_title_text=None)
            st.plotly_chart(figura_fabricantes, use_container_width=True)

        st.divider()
        st.subheader("Prioridad por fabricante")
        st.caption("Conteos por fabricante, ordenados por urgentes, hasta 1 mes y de más de 1 hasta 2 meses.")
        st.dataframe(prioridad, hide_index=True, use_container_width=True)

        st.divider()
        mostrar_exportacion_compras(datos, contenido, ruta.name)

    with inventario:
        colores_alcance = {
            "0 a 6 meses": "#14643C",
            "6 a 12 meses": "#C6EFCE",
            "12 a 24 meses": "#D9E578",
            "24 a 36 meses": "#FFB454",
            "Mayor a 36 meses": "#FF8C42",
            "Infinito": "#A12825",
            "Infinito nuevo": "#2563EB",
            SIN_STOCK_FISICO: "#94A3B8",
            "Sin clasificar": "#B6B6B6",
        }
        alcance_articulo = datos[ALCANCE].astype("string").str.strip().fillna("Sin clasificar")
        if MONTO_INVENTARIO in datos:
            valor_por_articulo = pd.to_numeric(datos[MONTO_INVENTARIO], errors="coerce")
            infinito = alcance_articulo.eq("Infinito")
            monto_por_alcance = valor_por_articulo.groupby(alcance_articulo).sum(min_count=1)
            montos_kpi = monto_por_alcance.map(
                lambda monto: f"${monto:,.0f}" if pd.notna(monto) else "Sin dato"
            )
            articulos_por_alcance = alcance_articulo.value_counts()
            tramos_hasta_doce = ["0 a 6 meses", "6 a 12 meses"]
            monto_hasta_doce = monto_por_alcance.reindex(tramos_hasta_doce, fill_value=0).sum(min_count=1)
            articulos_hasta_doce = int(articulos_por_alcance.reindex(tramos_hasta_doce, fill_value=0).sum())
            verde_oscuro = colores_alcance["0 a 6 meses"]
            verde_claro = colores_alcance["6 a 12 meses"]
            fondo_hasta_doce = f"linear-gradient(90deg,{verde_oscuro} 50%,{verde_claro} 50%)"

            marcas = nombres_fabricante(datos)
            articulos_infinito_por_marca = marcas.loc[infinito].value_counts()
            monto_infinito_por_marca = valor_por_articulo.loc[
                infinito & marcas.ne("Sin fabricante")
            ].groupby(marcas).sum(min_count=1).dropna().sort_values(ascending=False, kind="stable")
            fabricante_infinito = "Sin datos"
            detalle_fabricante = ""
            if not monto_infinito_por_marca.empty:
                fabricante_infinito = monto_infinito_por_marca.index[0]
                cantidad_fabricante = int(articulos_infinito_por_marca[fabricante_infinito])
                detalle_fabricante = (
                    f"${monto_infinito_por_marca.iloc[0]:,.0f} de monto · "
                    f"{cantidad_fabricante:,} artículos"
                )

            st.subheader("Indicadores de alcance de inventarios")
            mostrar_fila_kpis([
                ("Monto en infinito", montos_kpi.get("Infinito", "$0"),
                 colores_alcance["Infinito"], "#FF4B36", "#FFFFFF"),
                ("Monto con alcance mayor a 36 meses", montos_kpi.get("Mayor a 36 meses", "$0"),
                 colores_alcance["Mayor a 36 meses"], "#C25A19", "#1F2937"),
                ("Monto con alcance de 24 a 36 meses", montos_kpi.get("24 a 36 meses", "$0"),
                 colores_alcance["24 a 36 meses"], "#C77726", "#1F2937"),
            ], subtitulos=[
                f"{articulos_por_alcance.get(tramo, 0):,} artículos"
                for tramo in ("Infinito", "Mayor a 36 meses", "24 a 36 meses")
            ], altura=132)
            mostrar_fila_kpis([
                ("Fabricante con mayor monto en infinito", fabricante_infinito,
                 colores_alcance["Infinito"], "#FF4B36", "#FFFFFF"),
                ("Monto con alcance de 12 a 24 meses", montos_kpi.get("12 a 24 meses", "$0"),
                 colores_alcance["12 a 24 meses"], "#9EA849", "#1F2937"),
                ("Monto con alcance de 0 a 12 meses",
                 f"${monto_hasta_doce:,.0f}" if pd.notna(monto_hasta_doce) else "Sin dato",
                 fondo_hasta_doce, "#38834C", "#FFFFFF"),
            ], subtitulos=[
                detalle_fabricante,
                f"{articulos_por_alcance.get('12 a 24 meses', 0):,} artículos",
                f"{articulos_hasta_doce:,} artículos",
            ], altura=132)
            st.caption("Monto estimado en el Pipeline 02 como stock en mano × último precio de compra.")
            faltantes_monto = int(valor_por_articulo.isna().sum())
            if faltantes_monto:
                st.caption(f"{faltantes_monto:,} artículos sin monto válido quedan fuera de la suma.")

            st.divider()
            st.subheader("Participación del monto de inventario por alcance")
            orden_alcance = list(dict.fromkeys([*colores_alcance, *monto_por_alcance.index]))
            montos_ordenados = monto_por_alcance.reindex(orden_alcance)
            participaciones = montos_ordenados[montos_ordenados.gt(0)].rename_axis(
                "Clasificación"
            ).reset_index(name=MONTO_INVENTARIO)
            if participaciones.empty:
                st.info("No hay montos positivos para representar en el gráfico.")
            else:
                participaciones["Artículos"] = participaciones["Clasificación"].map(articulos_por_alcance)
                figura_alcance = px.pie(
                    participaciones, names="Clasificación", values=MONTO_INVENTARIO,
                    color="Clasificación", color_discrete_map=colores_alcance,
                    custom_data=["Artículos"],
                )
                figura_alcance.update_traces(
                    sort=False, direction="clockwise", rotation=0,
                    textfont=dict(size=18), textposition="inside", automargin=True,
                    texttemplate="<b>%{percent:.1%}</b>",
                    hovertemplate=(
                        "<b>%{label}</b><br>Monto: $%{value:,.0f}<br>"
                        "Artículos: %{customdata[0]:,}<br>Participación: %{percent:.1%}<extra></extra>"
                    ),
                )
                figura_alcance.update_layout(
                    margin=dict(t=30, r=35, b=30, l=35), height=590, showlegend=True,
                    legend_title_text="Clasificación de alcance",
                )
                st.plotly_chart(figura_alcance, use_container_width=True)

            st.divider()
        else:
            st.warning("Regenera el Pipeline 02 y el informe del 06 para mostrar el monto de inventario.")

        st.subheader("Cantidad de artículos por clasificación de alcance")
        campo = st.selectbox("Clasificar por", [ALCANCE, PERFIL, SEGMENTO])
        clasificacion_filtrada = alcance_articulo if campo == ALCANCE else datos[campo]
        resumen = conteos(clasificacion_filtrada)
        if MONTO_INVENTARIO in datos:
            monto_por_clase = valor_por_articulo.groupby(
                clasificacion_filtrada.fillna("Sin clasificar")
            ).sum(min_count=1)
            resumen[MONTO_INVENTARIO] = resumen["Clasificación"].map(monto_por_clase)

        izquierda, derecha = st.columns([3, 2])
        with izquierda:
            figura_articulos = px.bar(
                resumen, x="Clasificación", y="Artículos", text="Artículos",
                color="Clasificación" if campo == ALCANCE else None,
                color_discrete_map=colores_alcance,
                category_orders={"Clasificación": list(colores_alcance)} if campo == ALCANCE else None,
            )
            figura_articulos.update_layout(showlegend=False)
            st.plotly_chart(figura_articulos, use_container_width=True)
        with derecha:
            st.dataframe(
                resumen, hide_index=True, use_container_width=True,
                column_config={MONTO_INVENTARIO: st.column_config.NumberColumn(format="$%.0f")},
            )

        faltantes_excel_alcance = COLUMNAS_EXCEL_ALCANCE.keys() - set(datos.columns)
        if faltantes_excel_alcance:
            st.info(f"El Excel de alcance requiere: {', '.join(sorted(faltantes_excel_alcance))}.")
        else:
            st.download_button(
                "Descargar Excel de alcance de inventarios", excel_alcance(contenido),
                "alcance_de_inventarios.xlsx", MIME_EXCEL,
            )

        if MONTO_INVENTARIO in datos and not monto_infinito_por_marca.empty:
            st.divider()
            st.subheader("Inventario en infinito por fabricante · Top 10")
            top_infinito = monto_infinito_por_marca.head(10).rename_axis(
                FABRICANTE
            ).reset_index(name=MONTO_INVENTARIO)
            top_infinito["Artículos"] = top_infinito[FABRICANTE].map(articulos_infinito_por_marca)
            figura_infinito = px.bar(
                top_infinito, x=FABRICANTE, y=MONTO_INVENTARIO,
                custom_data=["Artículos"], color_discrete_sequence=[colores_alcance["Infinito"]],
                category_orders={FABRICANTE: top_infinito[FABRICANTE].tolist()},
            )
            figura_infinito.update_yaxes(tickprefix="$", tickformat=",.0f")
            figura_infinito.update_traces(hovertemplate=(
                "<b>%{x}</b><br>Monto en infinito: $%{y:,.0f}<br>"
                "Artículos: %{customdata[0]:,}<extra></extra>"
            ))
            st.plotly_chart(figura_infinito, use_container_width=True)

        if MONTO_INVENTARIO in datos and "Grupo de artículos" in datos:
            grupos_infinito = datos.loc[infinito, "Grupo de artículos"].astype("string").str.strip()
            grupos_infinito = grupos_infinito.replace("", pd.NA)
            monto_por_grupo = valor_por_articulo.loc[infinito].groupby(grupos_infinito).sum(min_count=1)
            top_grupos = (
                monto_por_grupo[monto_por_grupo.gt(0)].nlargest(5)
                .sort_values(ascending=True, kind="stable").reset_index(name=MONTO_INVENTARIO)
            )
            if not top_grupos.empty:
                st.divider()
                st.subheader("Inventario en infinito por grupo de artículos · Top 5")
                conteo_grupos = grupos_infinito.value_counts()
                top_grupos["Artículos"] = top_grupos["Grupo de artículos"].map(conteo_grupos)
                monto_total_infinito = monto_por_alcance.get("Infinito", 0)
                if monto_total_infinito > 0:
                    monto_top = top_grupos[MONTO_INVENTARIO].sum()
                    participacion_top = monto_top / monto_total_infinito
                    st.markdown(
                        f"**Monto total de inventario en Infinito** · ${monto_total_infinito:,.0f}  \n"
                        f"**Monto total de los {len(top_grupos)} grupos principales** · "
                        f"${monto_top:,.0f} ({participacion_top:.1%} del total en Infinito)"
                    )
                rojos = ["#FBA8A2", "#F47872", "#DC4845", "#B52B2A", "#8B1A1A"]
                figura_grupos = px.pie(
                    top_grupos, names="Grupo de artículos", values=MONTO_INVENTARIO,
                    color="Grupo de artículos",
                    color_discrete_map=dict(zip(top_grupos["Grupo de artículos"], rojos)),
                    custom_data=["Artículos"],
                )
                figura_grupos.update_traces(
                    sort=False, direction="clockwise", rotation=0,
                    textposition="inside", texttemplate="<b>%{percent:.1%}</b>",
                    hovertemplate=(
                        "<b>%{label}</b><br>Monto en infinito: $%{value:,.0f}<br>"
                        "Artículos: %{customdata[0]:,}<extra></extra>"
                    ),
                )
                figura_grupos.update_layout(
                    legend_title_text="Grupo de artículos", legend_traceorder="normal",
                )
                st.plotly_chart(figura_grupos, use_container_width=True)

        st.divider()
        with st.container(border=True):
            logo_n8n, detalle, accion = st.columns([1, 5, 3], vertical_alignment="center")
            logo_n8n.image(str(RUTA_LOGO_N8N), width=72)
            with detalle:
                st.subheader("Top 20 próximos a caer en infinito")
                st.caption(
                    "Genera reportes personalizados para vendedores con los 20 artículos "
                    "próximos a caer en la clasificación de inventario Infinito."
                )
            if accion.button("Ejecutar workflow de n8n", type="primary", use_container_width=True):
                with st.spinner("Enviando solicitud a n8n…"):
                    try:
                        respuesta = requests.get(URL_WEBHOOK_INFINITO, timeout=(5, 60))
                        respuesta.raise_for_status()
                    except requests.Timeout:
                        st.warning("n8n no respondió a tiempo. Revisa sus ejecuciones antes de reintentar.")
                    except requests.RequestException:
                        st.error("No se pudo confirmar la solicitud. Revisa el webhook en n8n.")
                    else:
                        st.success("n8n recibió la solicitud del análisis Top 20.")

    with metodologia:
        segmentos = datos[SEGMENTO].astype("string").str.strip()
        por_metodologia = segmentos.value_counts()
        colores_perfil = {
            "stock_regular": "#673B9B",
            "stock_puntual": "#FFE85B",
            "articulo_proyecto": "#A12825",
            "bajo_pedido_especial": "#CF423E",
        }
        st.subheader("Artículos por metodología de reabastecimiento")
        mostrar_fila_kpis([
            ("Forecast automático",
             int(por_metodologia.get("por_forecast_automatico", 0)),
             colores_perfil["stock_regular"] + "E6", "#B263FC", "#FFFFFF"),
            ("Revisión manual",
             int(por_metodologia.get("sin_forecast_por_revision_manual", 0)),
             colores_perfil["stock_puntual"], "#C79A19", "#1F2937"),
            ("Solo por pedido especial",
             int(por_metodologia.get("sin_forecast_por_pedido_especial", 0)),
             colores_perfil["articulo_proyecto"] + "E6", "#FF4B36", "#FFFFFF"),
        ], ayudas=[
            "6 meses o más con venta.",
            "Hasta 5 meses con venta.",
            "2 meses o menos con venta.",
        ])

        st.divider()
        st.subheader("Distribución de perfiles de demanda")
        mostrar_pastel(datos[PERFIL], colores_perfil)

        aplica_automatico = segmentos.eq("por_forecast_automatico")
        fabricantes_automaticos = nombres_fabricante(datos)[aplica_automatico]
        top_automaticos = fabricantes_automaticos.value_counts().sort_index().sort_values(
            ascending=False, kind="stable",
        ).head(3)
        if not top_automaticos.empty:
            st.divider()
            st.subheader("Ranking forecast automático")
            mostrar_fila_kpis([
                (f"#{puesto} · {fabricante}", int(cantidad),
                 colores_perfil["stock_regular"] + "E6", "#B263FC", "#FFFFFF")
                for puesto, (fabricante, cantidad) in enumerate(top_automaticos.items(), start=1)
            ])

        perfiles = ["stock_regular", "stock_puntual", "articulo_proyecto"]
        perfil_articulo = datos[PERFIL].astype("string").str.strip()
        perfiles_por_fabricante = pd.crosstab(
            nombres_fabricante(datos), perfil_articulo,
        ).reindex(columns=perfiles, fill_value=0).rename_axis(FABRICANTE).reset_index()
        top_perfiles = perfiles_por_fabricante.sort_values(
            ["stock_regular", "stock_puntual", FABRICANTE], ascending=[False, False, True],
        ).head(10)
        if not top_perfiles.empty:
            st.divider()
            st.subheader("Perfiles de demanda por fabricante · Top 10")
            barras_perfiles = top_perfiles.melt(
                id_vars=FABRICANTE, var_name="Perfil de demanda", value_name="Artículos",
            )
            figura_perfiles = px.bar(
                barras_perfiles, x=FABRICANTE, y="Artículos", color="Perfil de demanda",
                text="Artículos", barmode="group", color_discrete_map=colores_perfil,
                category_orders={
                    FABRICANTE: top_perfiles[FABRICANTE].tolist(),
                    "Perfil de demanda": perfiles,
                },
            )
            figura_perfiles.update_traces(textposition="outside", cliponaxis=False)
            figura_perfiles.update_layout(legend_title_text=None)
            st.plotly_chart(figura_perfiles, use_container_width=True)

        st.divider()
        st.subheader("Distribución de modelos ganadores en artículos aplicables a forecast automático")
        modelos = datos.loc[aplica_automatico, "best_model"].dropna().astype(str).str.strip()
        modelos = modelos[modelos.ne("")]
        nombres_modelos = sorted(modelos.unique())
        colores_modelos = {}
        if nombres_modelos:
            paleta_modelos = [
                "#4C1D73", "#7136A7", "#A06BC4", "#C05A9D",
                "#DB7DB0", "#EDA0C4", "#F8C9DF",
            ]
            posiciones = [
                i / max(len(nombres_modelos) - 1, 1)
                for i in range(len(nombres_modelos))
            ]
            colores_modelos = dict(zip(
                nombres_modelos, px.colors.sample_colorscale(paleta_modelos, posiciones),
            ))
        mostrar_pastel(modelos, colores_modelos)


if __name__ == "__main__":
    main()
