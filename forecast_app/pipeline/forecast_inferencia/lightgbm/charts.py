"""Gráficos y exportación de resultados globales de LightGBM (Pipeline 05).

Se llama desde lightgbm/pipeline.py, después de evaluar_enfoques().
No calcula métricas ni vuelve a entrenar modelos: solo reporta df_global.
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # Guardar PNG sin depender de una ventana gráfica.
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . config import TABLAS_LIGHTGBM, FIGURAS_LIGHTGBM, NOMBRES


from forecast_app.utils.reporting import (
    guardar_grafico_pastel_conteo,
    guardar_grafico_barras_conteo,
)

def asegurar_directorio(ruta):
    """
    Crea un directorio si no existe.
    """

    ruta = Path(ruta)
    ruta.mkdir(parents=True, exist_ok=True)

    return ruta

def guardar_reporte_global_lightgbm(
    df_global,
    prefijo="lightgbm_validacion",
    reports_dir=None,
):
    """Exportar tabla Excel y gráfica PNG del resumen global A/B/C.

    Parámetros
    ----------
    df_global : pd.DataFrame
        Una fila por modelo. Columnas: modelo, error_horizonte_pct,
        WAPE, error_horizonte_total, error_absoluto_total, RMSE.
    prefijo : str
        Identificador en los archivos (p. ej. 'lightgbm_test').
    reports_dir : str | Path | None
        Carpeta base de reports; si no se pasa, se infiere del proyecto.

    Devuelve
    --------
    dict : {'tabla': Path, 'figura': Path}
    """

    # 1. Comprobar las columnas requeridas para exportar y graficar.
    requeridas = ["modelo", "error_horizonte_pct", "WAPE",
                  "error_horizonte_total", "error_absoluto_total", "RMSE"]
    faltantes = [col for col in requeridas if col not in df_global.columns]
    if faltantes:
        raise ValueError(f"Faltan columnas en df_global: {faltantes}")
    if df_global.empty:
        raise ValueError("df_global está vacío.")
    if df_global["modelo"].duplicated().any():
        raise ValueError("df_global debe tener una fila por modelo.")

    # 2. Copiar los datos; no alterar el DataFrame que usa el pipeline.
    datos = df_global.copy()
    for columna in requeridas[1:]:
        datos[columna] = pd.to_numeric(datos[columna], errors="coerce")
    if not np.isfinite(datos[["error_horizonte_total", "error_absoluto_total", "RMSE"]].to_numpy(dtype=float)).all():
        raise ValueError("Las métricas de error absoluto y RMSE deben ser finitas.")
    if (datos[["error_horizonte_total", "error_absoluto_total", "RMSE"]] < 0).any().any():
        raise ValueError("Las métricas de magnitud de error no pueden ser negativas.")

    # 3. Ordenar por la métrica operativa principal: menor error del horizonte.
    datos = datos.sort_values(["error_horizonte_total", "WAPE", "RMSE", "modelo"])
    datos = datos.reset_index(drop=True)
    ganador = datos.loc[0, "modelo"]

    # 4. Preparar las carpetas EXACTAS de exportación del Pipeline 05.
    # Crear las carpetas si no existen.
    TABLAS_LIGHTGBM.mkdir(parents=True, exist_ok=True)
    FIGURAS_LIGHTGBM.mkdir(parents=True, exist_ok=True)

    # Construir las rutas de los archivos.
    ruta_tabla = TABLAS_LIGHTGBM / f"{prefijo}_metricas_globales.xlsx"
    ruta_figura = FIGURAS_LIGHTGBM / f"{prefijo}_comparacion_global.png"


    # 5. Exportar la tabla utilizando la función YA EXISTENTE en Pipeline 05.
    #    reporting.py ofrece funciones de conteo/histograma, no gráficos de
    #    barras con métricas agregadas; aquí se usa Matplotlib directamente.
    from ..export_results import exportar_dataframe_excel
    exportar_dataframe_excel(datos, ruta_tabla, "metricas_globales", index=False)

    # 6. Dibujar dos métricas porcentuales por modelo para contrastar:
    #    error operativo del horizonte vs error mensual WAPE.
    etiquetas = [NOMBRES.get(m, str(m)) for m in datos["modelo"]]
    posiciones = np.arange(len(datos))
    ancho = 0.34
    fig, ax = plt.subplots(figsize=(10.5, 5.4))

    valores_horizonte = datos["error_horizonte_pct"].to_numpy(dtype=float)
    valores_wape = datos["WAPE"].to_numpy(dtype=float)
    # Si la demanda total es cero, estos porcentajes pueden ser NaN.
    barras_horizonte = ax.barh(posiciones - ancho / 2,
                              np.nan_to_num(valores_horizonte, nan=0.0),
                              height=ancho, label="Error del horizonte (%)",
                              color="#146C94")
    barras_wape = ax.barh(posiciones + ancho / 2,
                         np.nan_to_num(valores_wape, nan=0.0),
                         height=ancho, label="WAPE mensual (%)",
                         color="#F0A44B")
    for barras, valores in ((barras_horizonte, valores_horizonte),
                           (barras_wape, valores_wape)):
        for barra, valor in zip(barras, valores):
            texto = f"{valor:.1f}%" if np.isfinite(valor) else "N/D"
            ax.annotate(texto, (barra.get_width(), barra.get_y() + barra.get_height() / 2),
                        xytext=(5, 0), textcoords="offset points", va="center", fontsize=9)

    ax.set_yticks(posiciones, etiquetas)
    ax.invert_yaxis()
    ax.set_xlabel("Error respecto a demanda real (%)")
    ax.set_title("LightGBM · Desempeño global por arquitectura", weight="bold", loc="left")
    ax.legend(loc="lower right", frameon=False)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.grid(axis="x", alpha=0.15)
    ax.set_axisbelow(True)
    maximo = np.nanmax(np.r_[valores_horizonte, valores_wape]) if np.isfinite(
        np.r_[valores_horizonte, valores_wape]).any() else 0
    ax.set_xlim(0, max(10, maximo * 1.22))
    fig.text(0.10, 0.025,
             f"Menor error acumulado del horizonte: {NOMBRES.get(ganador, ganador)}.  "
             "El error del horizonte agrega absolutos por artículo y ventana.",
             fontsize=9, color="#4D5661")
    fig.tight_layout(rect=(0, 0.055, 1, 1))
    fig.savefig(ruta_figura, dpi=200, bbox_inches="tight")
    plt.close(fig)

    return {"tabla": ruta_tabla, "figura": ruta_figura}



def guardar_pastel_ganadores(
    df,
    directorio_salida=FIGURAS_LIGHTGBM,
    titulo="Distribución de metodologias modelos LightGBM",
    nombre_archivo="distribucion_pastel_metodologia-lightGBM_ganadora_por_articulo.png",
    figsize=(8, 8),
    startangle=90,
    mostrar_leyenda=True
):
    """
    Input:
        df: best_model | articulos | pct

    Output:
        Ruta del gráfico PNG.
    """

    directorio_salida = asegurar_directorio(directorio_salida)
    ruta_salida = directorio_salida / nombre_archivo

    fig, ax = plt.subplots(figsize=figsize)

    valores = df["articulos"]
    categorias = df["best_model"]

    wedges, _, _ = ax.pie(
        valores,
        autopct="%1.1f%%",
        startangle=startangle
    )

    ax.set_title(titulo)
    ax.axis("equal")

    if mostrar_leyenda:
        etiquetas = [
            f"{modelo} | {cantidad} ({pct:.1f}%)"
            for modelo, cantidad, pct in zip(
                categorias,
                df["articulos"],
                df["pct"]
            )
        ]

        ax.legend(
            wedges,
            etiquetas,
            title="Modelo",
            loc="center left",
            bbox_to_anchor=(1, 0.5)
        )

    fig.tight_layout()
    fig.savefig(ruta_salida, dpi=300, bbox_inches="tight")
    plt.close(fig)

    return ruta_salida


def guardar_barras_ganadores(
    df,
    directorio_salida=FIGURAS_LIGHTGBM,
    titulo="Artículos ganados por metodología LightGBM",
    nombre_archivo="distribucion_barras_metodologia-lightGBM_ganadora_por_articulo.png",
    mostrar_porcentaje=True,
    color_barras="#4C78A8",
    figsize=(10, 6),
    rotacion_xticks=20,
    fontsize_etiqueta=10
):
    """
    Input:
        df: best_model | articulos | pct

    Output:
        Ruta del gráfico PNG.
    """

    directorio_salida = asegurar_directorio(directorio_salida)
    ruta_salida = directorio_salida / nombre_archivo

    fig, ax = plt.subplots(figsize=figsize)

    barras = ax.bar(
        df["best_model"],
        df["articulos"],
        color=color_barras
    )

    max_y = df["articulos"].max()

    for barra, cantidad, pct in zip(
        barras,
        df["articulos"],
        df["pct"]
    ):
        etiqueta = (
            f"{cantidad}\n({pct:.1f}%)"
            if mostrar_porcentaje
            else f"{cantidad}"
        )

        ax.text(
            barra.get_x() + barra.get_width() / 2,
            barra.get_height() + max_y * 0.01,
            etiqueta,
            ha="center",
            va="bottom",
            fontsize=fontsize_etiqueta
        )

    ax.set_title(titulo)
    ax.set_xlabel("Metodología LightGBM")
    ax.set_ylabel("Cantidad de artículos")
    ax.set_ylim(0, max_y * 1.18)
    ax.tick_params(axis="x", labelrotation=rotacion_xticks)
    ax.grid(axis="y", alpha=0.3)

    for etiqueta in ax.get_xticklabels():
        etiqueta.set_ha("right")

    fig.tight_layout()
    fig.savefig(ruta_salida, dpi=300, bbox_inches="tight")
    plt.close(fig)

    return ruta_salida


def guardar_heatmap_metricas_cluster(
    df,
    metrica="error_horizonte_pct",
    columna_segmento="segmento_cluster",
    directorio_salida=FIGURAS_LIGHTGBM,
    titulo=None,
    nombre_archivo=None,
    figsize=(10, 6),
    cmap="YlGnBu",
    dpi=300,
):
    """
    Genera un heatmap comparando las metodologías
    LightGBM A, B y C dentro de cada cluster.

    INPUT:
        df: DataFrame
            segmento_cluster | modelo |
            error_horizonte_pct | WAPE | RMSE | ...

        metrica: columna numérica que queremos graficar.

    OUTPUT:
        ruta_salida: Path del archivo PNG.
    """

    # =================================================
    # 1. VALIDAR COLUMNAS DE ENTRADA
    # =================================================

    columnas = [columna_segmento, "modelo", metrica]

    if not set(columnas).issubset(df.columns):
        raise ValueError(
            f"Faltan columnas requeridas: {columnas}"
        )

    if df.empty:
        raise ValueError("No existen métricas para graficar.")

    # =================================================
    # 2. TRANSFORMAR DATAFRAME A MATRIZ
    # =================================================
    # INPUT:
    #   Una fila por cluster y modelo.
    #
    # OUTPUT:
    #   Filas: clusters.
    #   Columnas: modelos A, B y C.
    #   Valores: métrica seleccionada.

    matriz = df.pivot(
        index=columna_segmento,
        columns="modelo",
        values=metrica
    )

    matriz = matriz.apply(
        pd.to_numeric, errors="coerce"
    ).replace([np.inf, -np.inf], np.nan)

    # Ordenar los clusters y metodologías.
    matriz = matriz.sort_index()

    orden_modelos = [
        "A_global",
        "B_global_cluster",
        "C_por_cluster_hibrido"
    ]

    columnas_ordenadas = [
        modelo for modelo in orden_modelos
        if modelo in matriz.columns
    ]

    matriz = matriz[columnas_ordenadas]

    if matriz.notna().sum().sum() == 0:
        raise ValueError("No existen métricas numéricas válidas.")

    # =================================================
    # 3. DEFINIR RUTA DE EXPORTACIÓN
    # =================================================

    directorio_salida = asegurar_directorio(
        directorio_salida
    )

    if titulo is None:
        titulo = f"Comparación metodologías LightGBM por cluster - {metrica}"

    if nombre_archivo is None:
        nombre_archivo = f"heatmap_metodologias_Vs_Clusters_{metrica}.png"

    ruta_salida = directorio_salida / nombre_archivo

    # =================================================
    # 4. GENERAR HEATMAP
    # =================================================

    fig, ax = plt.subplots(figsize=figsize)

    # No asignar valores artificiales a métricas faltantes.
    valores = np.ma.masked_invalid(
        matriz.to_numpy(dtype=float)
    )

    imagen = ax.imshow(
        valores,
        cmap=cmap,
        aspect="auto"
    )

    # Etiquetas de filas y columnas.
    ax.set_xticks(range(len(matriz.columns)))
    ax.set_xticklabels(matriz.columns)

    ax.set_yticks(range(len(matriz.index)))
    ax.set_yticklabels(matriz.index)

    ax.set_xlabel("Metodologías LightGBM")
    ax.set_ylabel("Clusters")
    ax.set_title(titulo)

    # Barra lateral de escala.
    barra_color = fig.colorbar(imagen, ax=ax)
    barra_color.set_label(metrica)

    # =================================================
    # 5. MOSTRAR VALORES DENTRO DE CADA CELDA
    # =================================================

    for i in range(len(matriz.index)):
        for j in range(len(matriz.columns)):

            valor = matriz.iloc[i, j]

            etiqueta = (
                f"{valor:.1f}%"
                if pd.notna(valor) and metrica.endswith("_pct")
                else f"{valor:.1f}"
                if pd.notna(valor)
                else "N/D"
            )

            ax.text(
                j, i, etiqueta,
                ha="center",
                va="center",
                color="black",
                fontsize=10
            )

    # =================================================
    # 6. EXPORTAR FIGURA
    # =================================================

    plt.setp(
        ax.get_xticklabels(),
        rotation=15,
        ha="right"
    )

    fig.tight_layout()

    fig.savefig(
        ruta_salida,
        dpi=dpi,
        bbox_inches="tight"
    )

    plt.close(fig)

    print(f"Heatmap exportado: {ruta_salida}")

    return ruta_salida

def guardar_barras_errores_globales(
    df,
    directorio_salida=FIGURAS_LIGHTGBM,
    titulo="Comparación de errores globales - LightGBM",
    nombre_archivo="lightgbm_errores_globales.png",
    figsize=(11, 6),
    dpi=300,
    rotacion_xticks=15
):
    """
    Genera barras agrupadas comparando dos métricas de
    error para cada metodología LightGBM (A, B y C).

    INPUT:
        df:
            modelo | error_horizonte_total |
            error_absoluto_total | WAPE | RMSE | ...

    OUTPUT:
        ruta_salida: Path del gráfico PNG.
    """

    # =================================================
    # 1. VALIDAR DATOS
    # =================================================

    columnas = [
        "modelo",
        "error_horizonte_total",
        "error_absoluto_total"
    ]

    if not set(columnas).issubset(df.columns):
        raise ValueError(
            f"Faltan columnas requeridas: {columnas}"
        )

    if df.empty:
        raise ValueError("No existen métricas para graficar.")

    datos = df[columnas].copy()

    if datos["modelo"].duplicated().any():
        raise ValueError("Existen metodologías duplicadas.")

    for columna in columnas[1:]:
        datos[columna] = pd.to_numeric(
            datos[columna], errors="raise"
        )

    if (
        not np.isfinite(datos[columnas[1:]].to_numpy()).all()
        or (datos[columnas[1:]] < 0).any().any()
    ):
        raise ValueError("Existen errores no válidos.")

    # =================================================
    # 2. ORDENAR METODOLOGÍAS
    # =================================================

    orden_modelos = [
        "A_global",
        "B_global_cluster",
        "C_por_cluster_hibrido"
    ]

    datos["modelo"] = pd.Categorical(
        datos["modelo"],
        categories=orden_modelos,
        ordered=True
    )

    datos = datos.sort_values("modelo")

    # =================================================
    # 3. PREPARAR RUTA DE EXPORTACIÓN
    # =================================================

    directorio_salida = asegurar_directorio(
        directorio_salida
    )

    ruta_salida = directorio_salida / nombre_archivo

    # =================================================
    # 4. GENERAR BARRAS AGRUPADAS
    # =================================================

    x = np.arange(len(datos))
    ancho = 0.35

    fig, ax = plt.subplots(figsize=figsize)

    barras_horizonte = ax.bar(
        x - ancho / 2,
        datos["error_horizonte_total"],
        width=ancho,
        label="Error operativo del horizonte"
    )

    barras_mensual = ax.bar(
        x + ancho / 2,
        datos["error_absoluto_total"],
        width=ancho,
        label="Error absoluto mensual"
    )

    # Mostrar el valor encima de cada barra.
    ax.bar_label(
        barras_horizonte,
        fmt="%.0f",
        padding=3
    )

    ax.bar_label(
        barras_mensual,
        fmt="%.0f",
        padding=3
    )

    # =================================================
    # 5. PERSONALIZAR GRÁFICO
    # =================================================

    ax.set_title(titulo)
    ax.set_xlabel("Metodología LightGBM")
    ax.set_ylabel("Error absoluto acumulado")

    ax.set_xticks(x)
    ax.set_xticklabels(
        datos["modelo"].astype(str),
        rotation=rotacion_xticks,
        ha="right"
    )

    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)

    max_error = datos[columnas[1:]].to_numpy().max()
    ax.set_ylim(0, max_error * 1.15 if max_error > 0 else 1)

    # =================================================
    # 6. EXPORTAR FIGURA
    # =================================================

    fig.tight_layout()

    fig.savefig(
        ruta_salida,
        dpi=dpi,
        bbox_inches="tight"
    )

    plt.close(fig)

    print(f"Gráfico de errores globales exportado: {ruta_salida}")

    return ruta_salida

def guardar_radiografia_boxplots_lightgbm(
    df,
    directorio_salida=FIGURAS_LIGHTGBM,
    titulo="Distribución de errores por metodología LightGBM",
    nombre_archivo="lightgbm_radiografia_boxplots.png",
    figsize=(14, 10),
    dpi=300,
    mostrar_fliers=True
):
    """
    Genera una figura con cuatro boxplots comparativos
    de las metodologías LightGBM A, B y C.

    INPUT:
        df: metricas_validacion["articulos"]

        Columnas:
        unique_id | modelo | ventana |
        bias_total_abs_periodo_evaluacion |
        error_horizonte_pct | WAPE | RMSE | ...

    OUTPUT:
        ruta_salida: Path del archivo PNG.
    """

    # =================================================
    # 1. DEFINIR MÉTRICAS Y MODELOS
    # =================================================

    metricas = [
        "bias_total_abs_periodo_evaluacion",
        "error_horizonte_pct",
        "WAPE",
        "RMSE"
    ]

    titulos = [
        "Error absoluto del horizonte",
        "Error del horizonte (%)",
        "WAPE (%)",
        "RMSE"
    ]

    modelos = [
        "A_global",
        "B_global_cluster",
        "C_por_cluster_hibrido"
    ]

    etiquetas = ["A", "B", "C"]

    # =================================================
    # 2. PREPARAR RUTA Y FIGURA
    # =================================================

    directorio_salida = asegurar_directorio(
        directorio_salida
    )

    ruta_salida = directorio_salida / nombre_archivo

    fig, axes = plt.subplots(
        nrows=2,
        ncols=2,
        figsize=figsize
    )

    # =================================================
    # 3. GENERAR LOS CUATRO BOXPLOTS
    # =================================================

    for ax, metrica, subtitulo in zip(
        axes.flat,
        metricas,
        titulos
    ):

        # Extraer valores de la métrica para A, B y C.
        datos_boxplot = []

        for modelo in modelos:

            valores = pd.to_numeric(
                df.loc[df["modelo"] == modelo, metrica],
                errors="coerce"
            )

            # Excluir métricas indefinidas o infinitas.
            valores = valores.replace(
                [np.inf, -np.inf], np.nan
            ).dropna()

            datos_boxplot.append(valores.to_numpy())

        # Generar un boxplot por metodología.
        ax.boxplot(
            datos_boxplot,
            tick_labels=etiquetas,
            showfliers=mostrar_fliers
        )

        ax.set_title(subtitulo)
        ax.set_xlabel("Metodología")
        ax.set_ylabel(subtitulo)
        ax.grid(axis="y", alpha=0.25)

    # =================================================
    # 4. PERSONALIZAR Y GUARDAR FIGURA
    # =================================================

    fig.suptitle(titulo, fontsize=15)

    fig.tight_layout()

    fig.savefig(
        ruta_salida,
        dpi=dpi,
        bbox_inches="tight"
    )

    plt.close(fig)

    print(f"Radiografía exportada: {ruta_salida}")

    return ruta_salida

def guardar_barras_apiladas_ganadores_por_cluster(
    df_resumen,
    columna_segmento="segmento_cluster",
    directorio_salida=FIGURAS_LIGHTGBM,
    titulo="Distribución de modelos ganadores por cluster",
    nombre_archivo="lightgbm_ganadores_por_cluster.png",
    figsize=(11, 6),
    dpi=300,
    mostrar_etiquetas=True
):
    """
    Genera una gráfica de barras horizontales apiladas al 100%,
    mostrando la proporción de artículos ganados por cada metodología
    dentro de cada cluster.

    INPUT:
        df_resumen:
            segmento_cluster | best_model | articulos | pct

    OUTPUT:
        ruta_salida:
            Path del archivo PNG exportado.
    """

    columnas_requeridas = [columna_segmento, "best_model", "pct"]

    if not set(columnas_requeridas).issubset(df_resumen.columns):
        raise ValueError(
            f"Faltan columnas requeridas: {columnas_requeridas}"
        )

    if df_resumen.empty:
        raise ValueError("df_resumen está vacío.")

    datos = df_resumen.copy()

    # 1. Pivotear para dejar:
    #    filas = clusters
    #    columnas = modelos
    #    valores = porcentaje
    matriz = datos.pivot(
        index=columna_segmento,
        columns="best_model",
        values="pct"
    ).fillna(0)

    # 2. Orden sugerido de modelos.
    orden_modelos = [
        "A_global",
        "B_global_cluster",
        "C_por_cluster_hibrido"
    ]

    columnas_presentes = [
        modelo for modelo in orden_modelos
        if modelo in matriz.columns
    ]

    matriz = matriz[columnas_presentes]

    # 3. Opcional: ordenar clusters alfabéticamente.
    matriz = matriz.sort_index()

    # 4. Crear figura.
    directorio_salida = asegurar_directorio(directorio_salida)
    ruta_salida = directorio_salida / nombre_archivo

    fig, ax = plt.subplots(figsize=figsize)

    base = np.zeros(len(matriz))

    for modelo in matriz.columns:
        valores = matriz[modelo].to_numpy()

        barras = ax.barh(
            y=np.arange(len(matriz)),
            width=valores,
            left=base,
            label=modelo
        )

        if mostrar_etiquetas:
            for barra, valor, izquierda in zip(barras, valores, base):
                if valor >= 5:
                    ax.text(
                        izquierda + valor / 2,
                        barra.get_y() + barra.get_height() / 2,
                        f"{valor:.1f}%",
                        ha="center",
                        va="center",
                        fontsize=9
                    )

        base = base + valores

    # 5. Personalización.
    ax.set_yticks(np.arange(len(matriz)))
    ax.set_yticklabels(matriz.index)

    ax.set_xlim(0, 100)
    ax.set_xlabel("Porcentaje de artículos ganados")
    ax.set_ylabel("Cluster")
    ax.set_title(titulo)

    ax.grid(axis="x", alpha=0.25)
    ax.set_axisbelow(True)

    ax.legend(
        title="Metodología ganadora",
        bbox_to_anchor=(1.02, 1),
        loc="upper left"
    )

    fig.tight_layout()
    fig.savefig(ruta_salida, dpi=dpi, bbox_inches="tight")
    plt.close(fig)

    print(f"Gráfico exportado: {ruta_salida}")

    return ruta_salida