"""Gráficos finales del Pipeline 05: StatsForecast vs. LightGBM.

Se invoca al final de main_pipeline.py mediante guardar_graficos_forecast(resultados).
Los gráficos usan métricas YA calculadas sobre los mismos meses de test.
No entrena modelos, no vuelve a evaluar y no modifica los DataFrames de entrada.

NOTA METODOLÓGICA: el ganador de LightGBM y los mejores modelos StatsForecast
se seleccionaron sobre test. Los resultados son retrospectivos; no son una
medición independiente del rendimiento futuro de esa selección.
"""

from pathlib import Path
import sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ============================================================
# RUTAS DE SALIDA (conservadas para compatibilidad)
# ============================================================
PROJECT_ROOT = Path(__file__).resolve().parents[3]
FORECAST_APP_DIR = PROJECT_ROOT / "forecast_app"
if str(FORECAST_APP_DIR) not in sys.path:
    sys.path.insert(0, str(FORECAST_APP_DIR))

REPORTS_DIR = FORECAST_APP_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures" / "05_forecast_inferencia"
TABLES_DIR = REPORTS_DIR / "tables" / "05_forecast_inferencia"

# Colores consistentes para identificar a cada familia en todos los gráficos.
COLORES = {"StatsForecast": "#4C78A8", "LightGBM": "#54A68A"}


def guardar_figura(fig, nombre_archivo):
    """INPUT: figura matplotlib y nombre PNG. OUTPUT: Path de la imagen."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    ruta = FIGURES_DIR / nombre_archivo
    fig.savefig(ruta, dpi=250, bbox_inches="tight")
    plt.close(fig)
    return ruta


def grafico_ganadores_familia(df_best_model):
    """INPUT: unique_id | familia | best_model | ... (una fila/SKU).
    PROCESO: cuenta artículos ganados por cada familia.
    OUTPUT: barra de distribución absoluta y porcentual por familia.
    """
    conteos = df_best_model["familia"].value_counts().reindex(
        ["StatsForecast", "LightGBM"], fill_value=0
    )
    total = int(conteos.sum())
    fig, ax = plt.subplots(figsize=(8, 5))
    barras = ax.bar(conteos.index, conteos.values,
                    color=[COLORES[f] for f in conteos.index])
    for barra, n in zip(barras, conteos.values):
        ax.annotate(f"{n:,} ({n / total:.1%})", (barra.get_x() + barra.get_width()/2, n),
                    xytext=(0, 5), textcoords="offset points", ha="center")
    ax.set_ylim(0, max(conteos.max() * 1.2, 1))
    ax.set_title("Artículos ganados por familia de modelos")
    ax.set_ylabel("Número de artículos")
    ax.grid(axis="y", alpha=.2)
    ax.set_axisbelow(True)
    fig.tight_layout()
    return guardar_figura(fig, "01_ganadores_por_familia.png")


def grafico_modelos_finales(df_best_model, top_n=12):
    """INPUT: unique_id | familia | best_model.
    PROCESO: cuenta los modelos finalmente asignados a los artículos.
    OUTPUT: barras horizontales con los modelos más frecuentes.
    """
    conteos = df_best_model["best_model"].value_counts().head(top_n).sort_values()
    fig, ax = plt.subplots(figsize=(10, max(4.5, len(conteos)*.45 + 1)))
    barras = ax.barh(conteos.index.astype(str), conteos.values, color="#4C78A8")
    ax.bar_label(barras, padding=3)
    ax.set_xlim(0, max(conteos.max()*1.18, 1))
    ax.set_xlabel("Artículos asignados")
    ax.set_title(f"Modelos seleccionados para inferencia futura (top {top_n})")
    ax.grid(axis="x", alpha=.2)
    ax.set_axisbelow(True)
    fig.tight_layout()
    return guardar_figura(fig, "02_modelos_seleccionados_por_articulo.png")


def grafico_wape_ganadores(df_best_model):
    """INPUT: unique_id | WAPE | familia | ...
    PROCESO: agrupa artículos por intervalos de WAPE real (no WAPE_ranking).
    OUTPUT: barras por intervalo, contando también indefinidos/infinitos.
    """
    wape = pd.to_numeric(df_best_model["WAPE"], errors="coerce")
    rango = pd.cut(
        wape.where(np.isfinite(wape)),
        bins=[0, 25, 50, 100, 150, np.inf],
        labels=["0–25%", "25–50%", "50–100%", "100–150%", ">150%"],
        include_lowest=True,
    ).astype("object")
    rango = rango.where(~np.isinf(wape), "Infinito").fillna("Sin dato")
    orden = ["0–25%", "25–50%", "50–100%", "100–150%", ">150%", "Infinito", "Sin dato"]
    tabla = pd.crosstab(rango, df_best_model["familia"])
    tabla = tabla.reindex(orden, fill_value=0).reindex(columns=list(COLORES), fill_value=0)
    fig, ax = plt.subplots(figsize=(11, 5.5))
    tabla.plot(kind="bar", stacked=True, color=[COLORES[x] for x in tabla.columns],
               rot=20, ax=ax)
    ax.set_title("Precisión mensual (WAPE) del modelo final por artículo")
    ax.set_ylabel("Número de artículos")
    ax.set_xlabel("WAPE del modelo ganador")
    ax.legend(title="Familia")
    ax.grid(axis="y", alpha=.2)
    ax.set_axisbelow(True)
    fig.tight_layout()
    return guardar_figura(fig, "03_wape_ganadores_por_familia.png")


def grafico_comparacion_errores(df_comparacion):
    """INPUT: unique_id | error_stats | error_lightgbm | mejora_abs | ...
    PROCESO: compara ambos errores por el MISMO artículo en los seis meses de test.
    OUTPUT: dispersión en escala log(1+x); diagonal indica igualdad.
    """
    datos = df_comparacion[["error_stats", "error_lightgbm", "familia_ganadora"]].copy()
    datos[["error_stats", "error_lightgbm"]] = datos[
        ["error_stats", "error_lightgbm"]].apply(pd.to_numeric, errors="coerce")
    datos = datos.replace([np.inf, -np.inf], np.nan).dropna(
        subset=["error_stats", "error_lightgbm"])
    datos = datos[(datos["error_stats"] >= 0) & (datos["error_lightgbm"] >= 0)]
    if datos.empty:
        return None
    fig, ax = plt.subplots(figsize=(7, 7))
    for familia, grupo in datos.groupby("familia_ganadora"):
        ax.scatter(np.log1p(grupo["error_stats"]),
                   np.log1p(grupo["error_lightgbm"]),
                   label=familia, color=COLORES.get(familia, "gray"),
                   alpha=.55, s=22)
    limite = np.log1p(datos[["error_stats", "error_lightgbm"]].to_numpy().max())
    ax.plot([0, limite], [0, limite], "--", color="gray", lw=1, label="Igual error")
    ax.set_xlim(0, limite*1.03 if limite else 1)
    ax.set_ylim(0, limite*1.03 if limite else 1)
    ax.set_xlabel("log(1 + error horizonte StatsForecast)")
    ax.set_ylabel("log(1 + error horizonte LightGBM)")
    ax.set_title("Comparación pareada del error operativo por artículo")
    ax.legend(title="Ganador por artículo")
    ax.grid(alpha=.2)
    fig.tight_layout()
    return guardar_figura(fig, "04_comparacion_pareada_errores.png")


def grafico_mejora_porcentual(df_comparacion):
    """INPUT: unique_id | mejora_pct | error_stats | error_lightgbm | ...
    PROCESO: distribuye las mejoras porcentuales individuales respecto a StatsForecast.
    OUTPUT: histograma de mejoras; omite casos con denominador cero.
    """
    mejora = pd.to_numeric(df_comparacion["mejora_pct"], errors="coerce")
    finitos = mejora[np.isfinite(mejora)]
    if finitos.empty:
        return None
    # El histograma evita perder todos los demás valores por unos pocos extremos.
    q01, q99 = finitos.quantile([.01, .99])
    if q01 == q99:
        q01, q99 = float(finitos.min()), float(finitos.max())
    dentro = finitos.between(q01, q99)
    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.hist(finitos[dentro], bins=30, color="#4C78A8", edgecolor="white")
    ax.axvline(0, color="black", linestyle="--", label="Empate")
    ax.set_xlabel("Mejora porcentual de LightGBM respecto a StatsForecast (%)")
    ax.set_ylabel("Artículos")
    ax.set_title("Distribución de mejora relativa por artículo")
    omitidos = (~dentro).sum() + (len(mejora)-len(finitos))
    ax.text(.98, .95, f"Fuera de vista / indefinidos: {omitidos}",
            transform=ax.transAxes, va="top", ha="right", fontsize=9)
    ax.legend()
    ax.grid(axis="y", alpha=.2)
    ax.set_axisbelow(True)
    fig.tight_layout()
    return guardar_figura(fig, "05_distribucion_mejora_porcentual.png")


def grafico_wape_pareado(df_best_stats, df_best_model):
    """INPUT: StatsForecast seleccionado y modelo final, ambos unique_id | WAPE.
    PROCESO: boxplots de WAPE por SKU antes/después de incorporar LightGBM.
    OUTPUT: distribución comparativa; excluye WAPE no finitos.
    """
    datos = df_best_stats[["unique_id", "WAPE"]].merge(
        df_best_model[["unique_id", "WAPE"]],
        on="unique_id", suffixes=("_stats", "_final"), validate="one_to_one")
    series = []
    for nombre in ["WAPE_stats", "WAPE_final"]:
        valores = pd.to_numeric(datos[nombre], errors="coerce")
        series.append(valores[np.isfinite(valores)].to_numpy())
    if any(len(s) == 0 for s in series):
        return None
    fig, ax = plt.subplots(figsize=(8, 5.5))
    ax.boxplot(series, tick_labels=["Solo StatsForecast", "Selección final híbrida"],
               showfliers=False)
    ax.set_ylabel("WAPE (%)")
    ax.set_title("Distribución del WAPE por artículo: base vs. sistema híbrido")
    ax.grid(axis="y", alpha=.2)
    ax.set_axisbelow(True)
    fig.tight_layout()
    return guardar_figura(fig, "06_boxplot_wape_base_vs_hibrido.png")


# ============================================================
# GRÁFICAS ADICIONALES PARA LA TESIS
# ============================================================

def preparar_modelos_y_clusters(resultados):
    """INPUT: df_best_model (unique_id | best_model | familia | error...)
              df_test (unique_id | ds | y)
              df_resultado_final (codigo_articulo | cluster_global | ...)
    PROCESO: une cluster y calcula error operativo porcentual por SKU.
    OUTPUT: DataFrame con best_model | cluster_global | error_operativo_pct.

    El porcentaje es |demanda total - forecast total| / demanda total * 100.
    Si la demanda del horizonte es cero, el porcentaje queda indefinido (NaN).
    """
    datos = resultados["df_best_model"].copy()
    matriz = resultados["df_resultado_final"]

    # Añadir cluster desde la matriz final, si está disponible.
    if "cluster_global" in matriz.columns:
        clusters = matriz[["codigo_articulo", "cluster_global"]].rename(
            columns={"codigo_articulo": "unique_id"}
        ).drop_duplicates("unique_id")
        datos = datos.drop(columns=["cluster_global"], errors="ignore")
        datos = datos.merge(clusters, on="unique_id", how="left", validate="one_to_one")

    # Calcular error operativo porcentual usando demanda REAL de test.
    error = "bias_total_abs_periodo_evaluacion"
    if error in datos.columns and "df_test" in resultados:
        demanda = (
            resultados["df_test"]
            .groupby("unique_id", as_index=False)["y"].sum()
            .rename(columns={"y": "demanda_real_test"})
        )
        datos = datos.merge(demanda, on="unique_id", how="left", validate="one_to_one")
        datos["error_operativo_pct"] = (
            100 * pd.to_numeric(datos[error], errors="coerce")
            / datos["demanda_real_test"].replace(0, np.nan)
        )
    return datos


def grafico_pastel_modelos(df):
    """INPUT: unique_id | best_model. PROCESO: cuenta modelos ganadores.
    OUTPUT: PNG con porcentajes y número de artículos por modelo.
    """
    conteos = df["best_model"].value_counts()
    if conteos.empty:
        return None

    fig, ax = plt.subplots(figsize=(9, 7))
    porciones, _, _ = ax.pie(
        conteos.values, startangle=90, autopct="%1.1f%%",
        pctdistance=.78, textprops={"fontsize": 9}
    )
    leyenda = [f"{modelo}: {n} artículos" for modelo, n in conteos.items()]
    ax.legend(porciones, leyenda, title="Modelo ganador",
              bbox_to_anchor=(1.02, 1), loc="upper left")
    ax.set_title("Distribución porcentual de modelos ganadores")
    fig.tight_layout()
    return guardar_figura(fig, "08_pastel_modelos_ganadores.png")


def grafico_modelos_por_cluster_vertical(datos):
    """INPUT: unique_id | best_model | cluster_global.
    PROCESO: calcula % de modelos ganadores DENTRO de cada cluster.
    OUTPUT: PNG con barras verticales apiladas al 100%, similar a la figura original.
    """
    if "cluster_global" not in datos:
        return None
    datos = datos.dropna(subset=["cluster_global", "best_model"])
    if datos.empty:
        return None

    conteos = pd.crosstab(datos["cluster_global"], datos["best_model"]).sort_index()
    totales = conteos.sum(axis=1)
    porcentajes = conteos.div(totales, axis=0).mul(100)
    colores = plt.get_cmap("tab20")
    fig, ax = plt.subplots(figsize=(12, 7))
    x = np.arange(len(porcentajes))
    base = np.zeros(len(porcentajes))

    # Ordenar los segmentos dentro de CADA barra de mayor a menor.
    leyenda = {}
    for j, (_, fila) in enumerate(porcentajes.iterrows()):
        altura = 0
        for modelo, pct in fila.sort_values(ascending=False).items():
            if pct <= 0:
                continue
            indice = list(porcentajes.columns).index(modelo)
            barra = ax.bar(j, pct, bottom=altura, color=colores(indice % colores.N))
            leyenda[modelo] = barra[0]
            if pct >= 5:
                ax.text(j, altura + pct / 2, f"{pct:.1f}%",
                        ha="center", va="center", fontsize=8,
                        bbox={"facecolor": "white", "alpha": .8, "edgecolor": "none", "pad": 1})
            altura += pct

    ax.set_xticks(x, [f"{c}\nn = {n}" for c, n in totales.items()])
    ax.set_ylim(0, 100)
    ax.set_ylabel("Participación de artículos dentro del cluster (%)")
    ax.set_xlabel("Cluster global")
    ax.set_title("Distribución de modelos ganadores por cluster")
    ax.legend([leyenda[m] for m in porcentajes.columns if m in leyenda],
              [m for m in porcentajes.columns if m in leyenda],
              title="Modelo ganador", bbox_to_anchor=(1.02, 1), loc="upper left")
    ax.grid(axis="y", alpha=.2)
    ax.set_axisbelow(True)
    fig.tight_layout()
    return guardar_figura(fig, "09_modelos_ganadores_por_cluster_vertical.png")


def grafico_boxplot_error_operativo(datos):
    """INPUT: best_model | error_operativo_pct (por artículo, test).
    PROCESO: muestra mediana, cuartiles y atípicos por modelo seleccionado.
    OUTPUT: PNG del boxplot. Demanda real cero => porcentaje indefinido, excluido.
    """
    if "error_operativo_pct" not in datos:
        return None
    datos = datos.copy()
    datos["error_operativo_pct"] = pd.to_numeric(datos["error_operativo_pct"], errors="coerce")
    datos = datos.replace([np.inf, -np.inf], np.nan).dropna(
        subset=["best_model", "error_operativo_pct"]
    )
    if datos.empty:
        return None

    orden = datos["best_model"].value_counts().index.tolist()
    series = [datos.loc[datos["best_model"] == m, "error_operativo_pct"] for m in orden]
    nombres = [f"{m}\n(n={len(s)})" for m, s in zip(orden, series)]
    fig, ax = plt.subplots(figsize=(max(10, len(orden)*1.4), 6))
    ax.boxplot(series, tick_labels=nombres, showfliers=True)
    ax.set_title("Error operativo porcentual por modelo ganador")
    ax.set_ylabel("Error del horizonte (%)")
    ax.tick_params(axis="x", labelrotation=25)
    ax.grid(axis="y", alpha=.2)
    fig.tight_layout()
    return guardar_figura(fig, "10_boxplot_error_operativo_pct.png")


def grafico_heatmap_error_cluster_modelo(datos):
    """INPUT: cluster_global | best_model | error_operativo_pct (por SKU).
    PROCESO: calcula MEDIANA del error porcentual y conteo por cluster/modelo.
    OUTPUT: PNG con heatmap: mediana (%) y n de artículos en cada celda.

    NOTA: solo incluye los artículos que GANÓ cada modelo. No compara
    candidatos sobre el mismo conjunto de SKU (hay sesgo de selección).
    """
    if not {"cluster_global", "error_operativo_pct"}.issubset(datos.columns):
        return None
    datos = datos.copy()
    datos["error_operativo_pct"] = pd.to_numeric(datos["error_operativo_pct"], errors="coerce")
    datos = datos.replace([np.inf, -np.inf], np.nan).dropna(
        subset=["cluster_global", "best_model", "error_operativo_pct"]
    )
    if datos.empty:
        return None

    grupos = datos.groupby(["cluster_global", "best_model"])["error_operativo_pct"]
    medianas = grupos.median().unstack().sort_index()
    conteos = grupos.size().unstack().reindex_like(medianas)
    matriz = np.ma.masked_invalid(medianas.to_numpy(dtype=float))

    fig, ax = plt.subplots(figsize=(max(9, len(medianas.columns)*1.3),
                                    max(4.5, len(medianas)*.8 + 1)))
    im = ax.imshow(matriz, aspect="auto", cmap="YlGnBu")
    ax.set_xticks(range(len(medianas.columns)), medianas.columns, rotation=30, ha="right")
    ax.set_yticks(range(len(medianas.index)), medianas.index.astype(str))
    for i in range(len(medianas)):
        for j in range(len(medianas.columns)):
            valor = medianas.iloc[i, j]
            if pd.notna(valor):
                ax.text(j, i, f"{valor:.1f}%\n(n={int(conteos.iloc[i, j])})",
                        ha="center", va="center", fontsize=8, color="black",
                        bbox={"facecolor": "white", "alpha": .75, "edgecolor": "none", "pad": 1})
    fig.colorbar(im, ax=ax, label="Mediana del error operativo (%)")
    ax.set_title("Error operativo de los modelos seleccionados por cluster")
    ax.set_xlabel("Modelo ganador")
    ax.set_ylabel("Cluster global")
    fig.tight_layout()
    return guardar_figura(fig, "11_heatmap_error_operativo_cluster_modelo.png")


def guardar_graficos_forecast(resultados):
    """Crea los gráficos del Pipeline 05 sin recalcular modelos.

    INPUT: dict resultados del main_pipeline.py:
      df_best_model: unique_id | familia | best_model | WAPE | bias_total_abs... 
      df_best_model_statsforecast: unique_id | WAPE | best_model | ...
      df_comparacion_modelos: unique_id | error_stats | error_lightgbm | mejora_pct | ...
      df_test: unique_id | ds | y (últimos meses reales)
      df_resultado_final: codigo_articulo | cluster_global (si existe) | ...
    PROCESO: genera gráficos generales y comparaciones; calcula solo columnas
             derivadas para visualización, sin modificar los DataFrames originales.
    OUTPUT: dict {nombre_grafico: Path}; guarda PNG en FIGURES_DIR.
    """
    best = resultados["df_best_model"]
    if best.empty:
        print("[GRÁFICOS] No hay artículos para visualizar.")
        return {}

    # Gráficos originales del reporte integrado.
    rutas = {
        "modelos_finales": grafico_modelos_finales(best),
        "wape_ganadores": grafico_wape_ganadores(best),
        "pastel_modelos": grafico_pastel_modelos(best),
    }
    if "familia" in best:
        rutas["ganadores_familia"] = grafico_ganadores_familia(best)

    comparacion = resultados.get("df_comparacion_modelos")
    if comparacion is not None and not comparacion.empty:
        rutas["comparacion_errores"] = grafico_comparacion_errores(comparacion)
        rutas["mejora_porcentual"] = grafico_mejora_porcentual(comparacion)
        rutas["wape_base_vs_hibrido"] = grafico_wape_pareado(
            resultados["df_best_model_statsforecast"], best
        )

    # Gráficos por modelo y cluster basados en los ganadores finales.
    datos = preparar_modelos_y_clusters(resultados)
    rutas["modelos_por_cluster"] = grafico_modelos_por_cluster_vertical(datos)
    rutas["boxplot_error_operativo"] = grafico_boxplot_error_operativo(datos)
    rutas["heatmap_error_operativo"] = grafico_heatmap_error_cluster_modelo(datos)

    rutas = {k: v for k, v in rutas.items() if v is not None}
    print(f"[GRÁFICOS] {len(rutas)} figuras guardadas en: {FIGURES_DIR}")
    return rutas
