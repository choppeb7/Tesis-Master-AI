"""Ejecutor del Pipeline 06: consolidar P02 + P05 y exportar Excel de Compras.

Ubicación: <raíz del repositorio>/scripts/run_06_reporte_compras.py
Ejecución desde la raíz:
    python scripts/run_06_reporte_compras.py

PREPARACIÓN:
1. Coloca consolidar_reporte_compras.py en:
   forecast_app/pipeline/reporte_compras/consolidar_reporte_compras.py
2. Ajusta las tres rutas en CONFIGURACIÓN.
3. Asegúrate de que P02 y P05 utilicen el mismo corte de información.
"""

from pathlib import Path
import sys
import traceback
import pandas as pd

# ============================================================
# 1. CONFIGURACIÓN DE ARCHIVOS (CAMBIAR SOLO ESTAS RUTAS)
# ============================================================
PROJECT_ROOT = Path(__file__).resolve().parents[1]
FORECAST_APP_DIR = PROJECT_ROOT / "forecast_app"

RUTA_P02 = FORECAST_APP_DIR / "data" / "output" / "df_OITM_Ventas_after_forecast_filter.xlsx"
RUTA_P05 = FORECAST_APP_DIR / "data" / "output" / "pipeline05_resultados_forecast_inferencia.xlsx"
RUTA_REPORTE = FORECAST_APP_DIR / "data" / "output" / "reporte_compras_final.xlsx"

# Permite importar módulos dentro de forecast_app/pipeline/.
if str(FORECAST_APP_DIR) not in sys.path:
    sys.path.insert(0, str(FORECAST_APP_DIR))

from pipeline.reporte_compras.consolidar_reporte_compras import generar_reporte_compras


def main():
    """INPUT: Excel P02 y Excel P05. OUTPUT: reporte Excel formateado."""
    print("\n" + "=" * 70)
    print("PIPELINE 06 | CONSOLIDACIÓN Y FORMATO DE COMPRAS")
    print("=" * 70)
    print(f"Archivo P02: {RUTA_P02}")
    print(f"Archivo P05: {RUTA_P05}")
    print(f"Salida:      {RUTA_REPORTE}")

    # 1. Verificar que ya existen los resultados de los pipelines previos.
    for ruta in (RUTA_P02, RUTA_P05):
        if not ruta.is_file():
            raise FileNotFoundError(f"No existe el archivo requerido: {ruta}")

    # 2. Leer Excel del P02 (base completa) y resultado final del P05.
    print("\n[PASO 1/3] Cargando los Excel de P02 y P05...")
    df_segmentado = pd.read_excel(RUTA_P02, dtype={"codigo_articulo": "string"})
    df_resultado_final = pd.read_excel(RUTA_P05, dtype={"codigo_articulo": "string"})
    print(f"Artículos P02: {len(df_segmentado):,}")
    print(f"Artículos P05: {len(df_resultado_final):,}")

    # 3. Adaptar el Excel P05 a la interfaz que espera el consolidador.
    resultados_05 = {"df_resultado_final": df_resultado_final}

    # 4. El módulo de consolidación hace el merge, selecciona las columnas
    #    visibles y aplica todos los estilos y reglas condicionales.
    print("\n[PASO 2/3] Consolidando y exportando reporte de Compras...")
    df_compras, ruta_excel = generar_reporte_compras(
        df_segmentado=df_segmentado,
        resultados_05=resultados_05,
        ruta_salida=RUTA_REPORTE,
    )

    # 5. Resumen de ejecución.
    print("\n[PASO 3/3] Verificando resultado...")
    print("\n" + "=" * 70)
    print("PIPELINE 06 | FINALIZADO")
    print("=" * 70)
    print(f"Artículos exportados: {len(df_compras):,}")
    print(f"Columnas exportadas:  {len(df_compras.columns):,}")
    if "compra_sugerida" in df_compras:
        print(f"Artículos con pedido: {(pd.to_numeric(df_compras['compra_sugerida'], errors='coerce') > 0).sum():,}")
    print(f"Archivo generado:      {ruta_excel}")
    return df_compras


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("\nERROR EN PIPELINE 06:\n", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)
