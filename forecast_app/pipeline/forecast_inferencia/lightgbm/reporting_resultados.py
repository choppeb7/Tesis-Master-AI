
"""
Generación de reportes del experimento LightGBM.

Reutilizable para:
- Validación temporal.
- Test independiente.
"""

# =====================================================
# IMPORTACIONES
# =====================================================

from .charts import (
    guardar_reporte_global_lightgbm,
    guardar_barras_errores_globales,
    guardar_pastel_ganadores,
    guardar_barras_ganadores,
    guardar_heatmap_metricas_cluster,
    guardar_radiografia_boxplots_lightgbm,
    guardar_barras_apiladas_ganadores_por_cluster,
)

from .evaluation import resumir_ganadores_por_cluster

from ..export_results import exportar_dataframe_excel
from .config import TABLAS_LIGHTGBM


# =====================================================
# FUNCIÓN PRINCIPAL DE REPORTING
# =====================================================

def generar_reportes_lightgbm(
    metricas,
    df_ganadores_articulo,
    df_resumen_ganadores,
    config,
    prefijo="lightgbm_validacion"
):
    """
    Genera los reportes y gráficos de LightGBM.

    INPUT:
        metricas: dict con tres DataFrames
            "global": modelo | error_horizonte_total |
                      error_absoluto_total | WAPE | ...

            "articulos": unique_id | modelo | ventana |
                         error_horizonte_pct | WAPE | RMSE | ...

            "segmentos": segmento_cluster | modelo |
                         error_horizonte_pct | WAPE | ...

        df_ganadores_articulo: DataFrame
            unique_id | best_model | segmento_cluster | ...

        df_resumen_ganadores: DataFrame
            best_model | articulos | pct

        config: LightGBMConfig

        prefijo: "lightgbm_validacion" o "lightgbm_test"

    OUTPUT:
        Diccionario con rutas de tablas y figuras.
    """

    # =================================================
    # 1. EXPORTAR Y GRAFICAR MÉTRICAS GLOBALES
    # =================================================

    reporte_global = guardar_reporte_global_lightgbm(
        df_global=metricas["global"],
        prefijo=prefijo
    )

    ruta_errores_globales = guardar_barras_errores_globales(
        df=metricas["global"],
        titulo="Error operativo vs. error absoluto - LightGBM",
        nombre_archivo=f"{prefijo}_errores_globales.png"
    )

    # =================================================
    # 2. DISTRIBUCIÓN GLOBAL DE GANADORES
    # =================================================

    ruta_pastel = guardar_pastel_ganadores(
        df=df_resumen_ganadores,
        titulo="Distribución de modelos ganadores LightGBM",
        nombre_archivo=f"{prefijo}_pastel_ganadores.png"
    )

    ruta_barras = guardar_barras_ganadores(
        df=df_resumen_ganadores,
        titulo="Artículos ganados por metodología LightGBM",
        nombre_archivo=f"{prefijo}_barras_ganadores.png"
    )

    # =================================================
    # 3. HEATMAPS DE RENDIMIENTO POR CLUSTER
    # =================================================

    ruta_heatmap_horizonte = guardar_heatmap_metricas_cluster(
        df=metricas["segmentos"],
        metrica="error_horizonte_pct",
        columna_segmento=config.columna_segmento,
        titulo="Error operativo por cluster y metodología",
        nombre_archivo=f"{prefijo}_heatmap_horizonte.png"
    )

    ruta_heatmap_wape = guardar_heatmap_metricas_cluster(
        df=metricas["segmentos"],
        metrica="WAPE",
        columna_segmento=config.columna_segmento,
        titulo="WAPE por cluster y metodología",
        nombre_archivo=f"{prefijo}_heatmap_wape.png"
    )

    # =================================================
    # 4. RADIOGRAFÍA DE BOXPLOTS POR ARTÍCULO
    # =================================================

    ruta_boxplots = guardar_radiografia_boxplots_lightgbm(
        df=metricas["articulos"],
        titulo="Radiografía de errores por metodología LightGBM",
        nombre_archivo=f"{prefijo}_radiografia_boxplots.png",
        mostrar_fliers=True
    )

    # =================================================
    # 5. GANADORES POR CLUSTER
    # =================================================
    print(f"{df_ganadores_articulo.columns=}", flush=True)
    df_resumen_cluster = resumir_ganadores_por_cluster(
        df_ganadores_articulo=df_ganadores_articulo,
        columna_segmento=config.columna_segmento
    )

    ruta_ganadores_cluster = (
        guardar_barras_apiladas_ganadores_por_cluster(
            df_resumen=df_resumen_cluster,
            columna_segmento=config.columna_segmento,
            titulo="Distribución de ganadores por cluster",
            nombre_archivo=f"{prefijo}_ganadores_cluster.png"
        )
    )

    # =================================================
    # 6. EXPORTAR TABLAS ADICIONALES
    # =================================================

    TABLAS_LIGHTGBM.mkdir(parents=True, exist_ok=True)

    ruta_ganadores_articulo = (
        TABLAS_LIGHTGBM / f"{prefijo}_ganadores_articulo.xlsx"
    )

    ruta_resumen_ganadores = (
        TABLAS_LIGHTGBM / f"{prefijo}_resumen_ganadores.xlsx"
    )

    ruta_resumen_cluster = (
        TABLAS_LIGHTGBM / f"{prefijo}_resumen_ganadores_cluster.xlsx"
    )

    exportar_dataframe_excel(
        df_exportar=df_ganadores_articulo,
        ruta_exportacion=ruta_ganadores_articulo,
        nombre_hoja="Ganadores_Articulo",
        index=False
    )

    exportar_dataframe_excel(
        df_exportar=df_resumen_ganadores,
        ruta_exportacion=ruta_resumen_ganadores,
        nombre_hoja="Resumen_Ganadores",
        index=False
    )

    exportar_dataframe_excel(
        df_exportar=df_resumen_cluster,
        ruta_exportacion=ruta_resumen_cluster,
        nombre_hoja="Ganadores_Cluster",
        index=False
    )

    # =================================================
    # 7. CONSOLIDAR RUTAS DE SALIDA
    # =================================================

    return {
        "tablas": {
            "global": reporte_global["tabla"],
            "ganadores_articulo": ruta_ganadores_articulo,
            "resumen_ganadores": ruta_resumen_ganadores,
            "resumen_ganadores_cluster": ruta_resumen_cluster
        },

        "figuras": {
            "global": reporte_global["figura"],
            "errores_globales": ruta_errores_globales,
            "pastel_ganadores": ruta_pastel,
            "barras_ganadores": ruta_barras,
            "heatmap_horizonte": ruta_heatmap_horizonte,
            "heatmap_wape": ruta_heatmap_wape,
            "boxplots_articulos": ruta_boxplots,
            "ganadores_por_cluster": ruta_ganadores_cluster
        },

        "df_resumen_ganadores_cluster": df_resumen_cluster
    }
