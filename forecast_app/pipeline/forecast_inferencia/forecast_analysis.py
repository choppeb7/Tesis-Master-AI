from forecast_app.utils.reporting import (
    guardar_grafico_barras_conteo,
    guardar_grafico_pastel_conteo,
    preparar_resumen_conteo,
)

from .export_results import exportar_dataframe_excel
from .forecast_config import FIGURES_DIR, TABLES_DIR


TABLAS_STATSFORECAST_PURO = {
    "ganadores": TABLES_DIR / "Statsforecast_puro" / "01_ganadores_por_articulo.xlsx",
    "por_modelo": TABLES_DIR / "Statsforecast_puro" / "02_resumen_ganadores_por_modelo.xlsx",
    "por_familia": TABLES_DIR / "Statsforecast_puro" / "03_resumen_ganadores_por_familia.xlsx",
}
FIGURAS_STATSFORECAST_PURO = {
    "barras_modelo": FIGURES_DIR / "Statsforecast_puro" / "01_barras_ganadores_por_modelo.png",
    "pastel_modelo": FIGURES_DIR / "Statsforecast_puro" / "02_pastel_ganadores_por_modelo.png",
    "pastel_familia": FIGURES_DIR / "Statsforecast_puro" / "03_pastel_ganadores_por_familia.png",
}


def resumir_dummy_por_categoria_wape(df_best_model):
    """Resume las victorias del dummy dentro de cada categoría de WAPE."""
    gana_dummy = df_best_model["best_model"].str.lower().str.startswith(
        "dummy_promedio_", na=False
    )

    resumen = (
        df_best_model.assign(gana_dummy=gana_dummy)
        .groupby("WAPE_categoria", sort=False)["gana_dummy"]
        .agg(articulos="size", victorias_dummy="sum")
        .reset_index()
    )
    resumen["pct_dummy"] = (
        100 * resumen["victorias_dummy"] / resumen["articulos"]
    ).round(1)

    return resumen


def guardar_reporte_statsforecast_puro(df_best_stats):
    """Exporta los ganadores del bloque estadístico y del promedio histórico."""
    claves = ["unique_id", "best_model"]
    if (df_best_stats.empty or df_best_stats[claves].isna().any().any()
            or df_best_stats["unique_id"].duplicated().any()):
        raise ValueError("El reporte estadístico requiere un ganador informado por artículo.")

    ganadores = df_best_stats.copy()
    gana_dummy = ganadores["best_model"].str.lower().str.startswith("dummy_promedio_")
    ganadores["familia"] = "StatsForecast"
    ganadores.loc[gana_dummy, "familia"] = "Promedio histórico"

    tablas = {
        "ganadores": ganadores,
        "por_modelo": preparar_resumen_conteo(ganadores, columna="best_model"),
        "por_familia": preparar_resumen_conteo(ganadores, columna="familia"),
    }
    for nombre, datos in tablas.items():
        exportar_dataframe_excel(
            datos, TABLAS_STATSFORECAST_PURO[nombre], nombre_hoja=nombre
        )

    ruta_barras = FIGURAS_STATSFORECAST_PURO["barras_modelo"]
    guardar_grafico_barras_conteo(
        ganadores, columna="best_model", directorio_salida=ruta_barras.parent,
        titulo="Artículos ganados por modelo del bloque estadístico",
        nombre_archivo=ruta_barras.name, mostrar_porcentaje=False,
    )
    for clave, columna, titulo in (
        ("pastel_modelo", "best_model", "Participación de los modelos del bloque estadístico"),
        ("pastel_familia", "familia", "StatsForecast frente al promedio histórico"),
    ):
        ruta = FIGURAS_STATSFORECAST_PURO[clave]
        guardar_grafico_pastel_conteo(
            ganadores, columna=columna, directorio_salida=ruta.parent,
            titulo=titulo, nombre_archivo=ruta.name,
        )
