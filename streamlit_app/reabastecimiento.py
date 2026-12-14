"""Dashboard de Compras. Ejecutar con streamlit run streamlit_app/reabastecimiento.py."""

from base64 import b64encode
from datetime import datetime, timedelta, timezone
from html import escape
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pandas as pd
import plotly.express as px
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for ruta in (PROJECT_ROOT, PROJECT_ROOT / "forecast_app"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

from pipeline.reporte_compras.consolidar_reporte_compras import (
    COLUMNAS_VISIBLES,
    exportar_excel_compras,
)
from scripts.run_master import RUTA_ESTADO, RUTA_LOG, RUTA_P06, RUTA_REPORTE


NOMBRE_PANEL = "ReabastinAItor"
RUTA_LOGO = Path(__file__).resolve().parent / "assets" / "cerosa.png"
FABRICANTE = "Fabricante"
PERFIL = "perfil de demanda"
ALCANCE = "clasificación alcance inventario 24m"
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
COLUMNAS_PANEL = {
    FABRICANTE, PERFIL, ALCANCE, SEGMENTO, REORDEN, MESES_REORDEN,
    "decision_compra", "best_model",
}


@st.cache_data(show_spinner=False)
def leer_excel(contenido):
    return pd.read_excel(
        BytesIO(contenido), sheet_name="Compras",
        dtype={"Código de artículo": "string"},
    )


def nombres_fabricante(datos):
    return datos[FABRICANTE].astype("string").str.strip().replace("", pd.NA).fillna(
        "Sin fabricante"
    )


def contar_compra_urgente(datos):
    decision = datos["decision_compra"].fillna("").astype(str).str.strip().str.casefold()
    return int(decision.str.startswith("comprar urgent").sum())


def mostrar_fila_kpis(tarjetas, subtitulos=None, ayudas=None, altura=None):
    textos_secundarios = subtitulos or [""] * len(tarjetas)
    textos_ayuda = ayudas or [""] * len(tarjetas)
    estilo_altura = (
        f"height:{altura}px;box-sizing:border-box;overflow-y:auto;"
        if altura is not None else "min-height:108px;"
    )
    for columna, (titulo, valor, fondo, borde, color_texto), subtitulo, ayuda in zip(
        st.columns(len(tarjetas)), tarjetas, textos_secundarios, textos_ayuda
    ):
        texto_valor = f"{valor:,}" if isinstance(valor, int) else str(valor)
        texto_secundario = (
            f'<div style="font-size:0.8rem;margin-top:8px;">{escape(subtitulo)}</div>'
            if subtitulo else ""
        )
        atributo_ayuda = f' title="{escape(ayuda)}"' if ayuda else ""
        columna.markdown(
            f'<div{atributo_ayuda} style="background:{fondo};border:1px solid {borde};border-radius:14px;'
            f'padding:14px 16px;{estilo_altura}color:{color_texto};margin-bottom:12px;">'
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


@st.cache_data(show_spinner=False, max_entries=16)
def excel_filtrado(contenido, fabricantes):
    datos = leer_excel(contenido)
    filtrado = datos.loc[nombres_fabricante(datos).isin(fabricantes)]
    grupos = {etiqueta: grupo for origen, etiqueta, grupo in COLUMNAS_VISIBLES
              if origen != "__FORECAST__"}
    grupos.update({columna: "FORECAST" for columna in filtrado if columna.startswith("forecast_")})
    with TemporaryDirectory() as directorio:
        ruta = Path(directorio) / "reporte_compras_filtrado.xlsx"
        exportar_excel_compras(filtrado, grupos, ruta)
        return ruta.read_bytes()


def mostrar_actualizacion():
    st.subheader("Actualización de datos")
    if RUTA_ESTADO.is_file():
        try:
            estado = json.loads(RUTA_ESTADO.read_text(encoding="utf-8"))
            st.caption(f"{estado.get('estado', '')} · {estado.get('fecha', '')}")
            st.caption(estado.get("mensaje", ""))
        except (ValueError, OSError):
            st.caption("Estado de ejecución no disponible.")

    if st.button("Ejecutar los seis pipelines", type="primary", use_container_width=True):
        with st.status("Ejecutando el pipeline maestro…", expanded=True) as panel:
            try:
                with subprocess.Popen(
                    [sys.executable, "-u", str(PROJECT_ROOT / "scripts" / "run_master.py")],
                    cwd=PROJECT_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                ) as proceso:
                    for linea in proceso.stdout:
                        st.text(linea.rstrip())
                    codigo = proceso.wait()
            except OSError as error:
                st.error(str(error))
                codigo = 1
            if codigo:
                panel.update(label="La actualización falló", state="error")
            else:
                panel.update(label="Informe actualizado", state="complete")
                st.rerun()

    if RUTA_LOG.is_file():
        st.caption(f"Registro local: {RUTA_LOG.name}")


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
    with st.sidebar:
        mostrar_actualizacion()

    ruta = RUTA_P06 if RUTA_P06.is_file() else RUTA_REPORTE
    if not ruta.is_file():
        st.info("Ejecuta los seis pipelines para publicar el primer informe de Compras.")
        return
    try:
        contenido = ruta.read_bytes()
        datos = leer_excel(contenido)
    except (OSError, ValueError) as error:
        st.error(f"No se pudo leer el informe de Compras: {error}")
        return
    faltantes = COLUMNAS_PANEL - set(datos.columns)
    if faltantes:
        st.error(f"Faltan columnas en el informe del Pipeline 06: {', '.join(sorted(faltantes))}")
        return

    fecha_reporte = datetime.fromtimestamp(
        ruta.stat().st_mtime, timezone(timedelta(hours=-6))
    )
    st.caption(f"Informe global · {len(datos):,} artículos · {fecha_reporte:%d/%m/%Y %H:%M}")
    prioridad, global_reorden = preparar_prioridad(datos)
    inicio, metodologia, inventario = st.tabs(
        ["Resumen ejecutivo", "Metodología de reabastecimiento", "Segmentación de inventario"]
    )
    with inicio:
        por_clasificacion = global_reorden.set_index("Clasificación")["Artículos"]
        meses = pd.to_numeric(datos[MESES_REORDEN], errors="coerce")
        muy_cercanos = meses.gt(0) & meses.lt(1)
        cercanos_uno_a_dos = meses.ge(1) & meses.lt(2)
        tramos_mas_de_dos = [
            "Próximo a reorden en más de 2 y hasta 3 meses",
            "Reorden en más de 3 meses",
        ]
        mas_de_dos_meses = int(por_clasificacion[tramos_mas_de_dos].sum())
        altura_tarjetas_resumen = 132
        st.subheader("Indicadores de reorden")
        mostrar_fila_kpis([
            ("Compra urgente", contar_compra_urgente(datos),
             "#A12825E6", "#FF4B36", "#FFFFFF"),
            ("Muy cercanos a stock mínimo", int(muy_cercanos.sum()),
             COLORES_REORDEN[CRITERIOS_PRIORIDAD[1]], "#C25A19", "#1F2937"),
            ("Cercanos a stock mínimo", int(cercanos_uno_a_dos.sum()),
             COLORES_REORDEN[CRITERIOS_PRIORIDAD[2]], "#C79A19", "#1F2937"),
            ("Más de 2 meses hasta stock mínimo", mas_de_dos_meses,
             COLORES_REORDEN[tramos_mas_de_dos[0]], "#38834C", "#1F2937"),
        ], altura=altura_tarjetas_resumen, ayudas=[
            "Artículos sin stock disponible o que alcanzaron el punto de reorden.",
            "Más de 0 y menos de 1 mes hasta el punto de reorden.",
            "Desde 1 mes y menos de 2 meses hasta el punto de reorden.",
            "",
        ])
        st.divider()
        st.subheader("Semáforo global de reorden")
        urgentes = int(por_clasificacion[CRITERIOS_PRIORIDAD[0]])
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
            cercanos = nombres_fabricante(datos)[muy_cercanos].value_counts()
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
            urgente, hasta_uno, hasta_dos = CRITERIOS_PRIORIDAD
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
        st.subheader("Exportar Excel de Compras")
        marcas = nombres_fabricante(datos)
        seleccion = st.multiselect(
            "Fabricantes para exportar", sorted(marcas.unique()),
            placeholder="Todos los fabricantes",
            help="Este filtro solo se aplica a la vista previa y al Excel descargado.",
        )
        vista = datos.loc[marcas.isin(seleccion)] if seleccion else datos
        st.caption(f"{len(vista):,} de {len(datos):,} artículos incluidos en la descarga")
        st.dataframe(vista.head(30), hide_index=True, use_container_width=True)
        if seleccion:
            try:
                descarga = excel_filtrado(contenido, tuple(sorted(seleccion)))
            except (OSError, ValueError) as error:
                st.error(f"No se pudo generar el Excel filtrado: {error}")
            else:
                st.download_button("Descargar Excel filtrado", descarga,
                                   "reporte_compras_filtrado.xlsx", MIME_EXCEL)
        else:
            st.download_button("Descargar Excel completo", contenido, ruta.name, MIME_EXCEL)

    with inventario:
        campo = st.selectbox("Clasificar por", [ALCANCE, PERFIL, SEGMENTO])
        resumen = conteos(datos[campo])
        izquierda, derecha = st.columns([3, 2])
        with izquierda:
            st.plotly_chart(px.bar(resumen, x="Clasificación", y="Artículos", text="Artículos"),
                            use_container_width=True)
        with derecha:
            st.dataframe(resumen, hide_index=True, use_container_width=True)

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
