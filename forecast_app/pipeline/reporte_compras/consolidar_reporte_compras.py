"""Pipeline 06: reporte Excel de Compras a partir de P02 + P05.

INPUT:
    df_segmentado (P02): una fila por codigo_articulo, inventario y clasificación.
    resultados_05 (P05): dict con 'df_resultado_final' y forecasts por artículo.
OUTPUT:
    df_compras: SOLO las columnas indicadas en COLUMNAS_VISIBLES, en ese orden.
    ruta_excel: archivo Excel con colores, anchos y filtros.
"""

from pathlib import Path
import re
import numpy as np
import pandas as pd
from ..data_preparation.inventory_rules import SIN_STOCK_FISICO
from ..data_preparation.manufacturer_params import COLUMNA_COBERTURA, mascara_meses_cobertura
from ..forecast_eda.eda_matrix_preparation import extraer_fecha_desde_columna_venta
from ..forecast_eda.ventas_forecast import COLUMNA_DIFERENCIA_NOTA, ETIQUETA_DIFERENCIA_NOTA

from datetime import datetime, date
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.formatting.rule import FormulaRule
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_points
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl import load_workbook


# ============================================================
# 1. CONFIGURACIÓN: COLUMNAS VISIBLES Y ORDEN DEL EXCEL
#    (columna_origen, encabezado_excel, grupo_visual)
#    - El orden de esta lista ES el orden del Excel.
#    - Si eliminas una línea, esa columna NO se exporta.
#    - "__VENTAS__" inserta los meses y totales de P02.
#    - "__FORECAST__" inserta automáticamente los meses P05.
# ============================================================

COLUMNAS_VISIBLES = [
    ("codigo_articulo", "Código de artículo", "IDENTIFICACIÓN"),
    ("descripcion_completa", "Descripción del artículo", "IDENTIFICACIÓN"),
    ("numero_catalogo_fabricante", "Número de catálogo de fabricante", "IDENTIFICACIÓN"),
    ("unidad_medida_inventario", "Unidad de medida de ventas", "IDENTIFICACIÓN"),
    ("costo_promedio_articulo", "Costo promedio del artículo", "IDENTIFICACIÓN"),
    ("codigo_bodega", "Almacén predeterminado", "IDENTIFICACIÓN"),
    ("descripcion_idioma_extranjero", "Descripción en idioma extranjero", "IDENTIFICACIÓN"),
    ("grupo_articulo", "Grupo de artículos", "IDENTIFICACIÓN"),
    ("categoria", "Categoría", "IDENTIFICACIÓN"),
    ("subcategoria", "Subcategoría", "IDENTIFICACIÓN"),
    ("tipo", "Tipo", "IDENTIFICACIÓN"),
    ("marca_fabricante", "Fabricante", "IDENTIFICACIÓN"),
    ("proveedor_predeterminado", "Proveedor predeterminado", "IDENTIFICACIÓN"),
    ("ultima_fecha_compra", "Ultima fecha de compra", "COMPRAS"),
    ("ultimo_precio_compra", "Ultimo precio compra", "COMPRAS"),
    ("__VENTAS__", "", "VENTAS"),
]

MESES = [
    ("enero", "Ene"), ("febrero", "Feb"), ("marzo", "Mar"),
    ("abril", "Abr"), ("mayo", "May"), ("junio", "Jun"),
    ("julio", "Jul"), ("agosto", "Ago"), ("septiembre", "Sep"),
    ("octubre", "Oct"), ("noviembre", "Nov"), ("diciembre", "Dic"),
]

PATRON_MES_VENTA = re.compile(r"(?:Ene|Feb|Mar|Abr|May|Jun|Jul|Ago|Sep|Oct|Nov|Dic)_\d{4}")
PATRON_TOTAL_ANUAL = re.compile(r"Total_\d{4}")
PATRON_MES_FORECAST = re.compile(r"forecast_\d{4}_\d{2}")

COLUMNAS_VISIBLES.extend([
    ("total_general", "Total_General", "VENTAS"),
    ("venta_promedio_mensual_24m", "venta promedio mensual 24m", "VENTAS"),
    ("lead_time_meses", "lead time en meses", "VENTAS"),
    ("factor_seguridad_meses", "factor de seguridad en meses", "VENTAS"),
    ("punto_stock_reorden", "punto stock mínimo", "VENTAS"),
    ("stock_disponible_proyectado", "Stock disponible proyectado", "INVENTARIO"),
    ("stock_maximo", "Stock máximo", "INVENTARIO"),
    ("stock_en_mano", "Stock", "INVENTARIO"),
    ("monto_inventario", "Monto de inventario", "INVENTARIO"),
    ("stock_comprometido", "Stock comprometido", "INVENTARIO"),
    ("stock_en_pedido_transito", "Stock solicitado", "INVENTARIO"),

    ("alcance_inventario_24m", "alcance de inventario en meses", "INVENTARIO"),
    ("meses_hasta_reorden", "Meses hasta reorden", "INVENTARIO"),
    ("clasificacion_meses_hasta_reorden", "Clasificación de reorden", "CLASIFICACIÓN"),
    ("clasificacion_alcance_inventario_24m", "clasificación alcance inventario 24m", "VENTAS"),
    ("tipo_abastecimiento", "perfil de demanda", "CLASIFICACIÓN"),
    ("segmento_forecast", "metodología de reabastecimiento", "CLASIFICACIÓN"),
    ("aplica_forecast_automatico", "aplica_forecast_automatico", "CLASIFICACIÓN"),
    (COLUMNA_DIFERENCIA_NOTA, ETIQUETA_DIFERENCIA_NOTA, "CLASIFICACIÓN"),
    (COLUMNA_COBERTURA, COLUMNA_COBERTURA, "FORECAST"),
    ("__FORECAST__", "", "FORECAST"),
    ("demanda_proyectada", "demanda_proyectada", "FORECAST"),
    ("cantidad_sugerida_pedir", "compra_sugerida", "PEDIDO"),
    ("best_model", "best_model", "CLASIFICACIÓN"),
    ("decision_compra", "decision_compra", "CLASIFICACIÓN"),
    ("deficit_punto_reorden", "prioridad_reorden", "VENTAS")
])

# Campos que pueden faltar, incluidos los metadatos OITM en extracciones anteriores.
CAMPOS_OPCIONALES = {
    COLUMNA_DIFERENCIA_NOTA,
    "numero_catalogo_fabricante", "descripcion_idioma_extranjero", "costo_promedio_articulo",
    "proveedor_predeterminado", "total_general",
}

# ============================================================
# 2. CONFIGURACIÓN DEL FORMATO DE COMPRAS
#    Cambia colores y tamaños aquí sin modificar el exportador.
#    Los tamaños están expresados en PÍXELES.
# ============================================================
COLORES = {
    "IDENTIFICACIÓN": "#D1D5DB",  # Gris, como la plantilla de Compras
    "COMPRAS": "#D1D5DB",
    "VENTAS": "#D1D5DB",
    "INVENTARIO": "#D1D5DB",
    "FORECAST": "#86C8D7",         # Celeste pronósticos
    "PEDIDO": "#F7B57F",           # Naranja compra sugerida
    "CLASIFICACIÓN": "#D1D5DB",
}

# Reglas de color (se aplican SOLO a las celdas, no a toda la fila).
COLOR_VENTA_POSITIVA = "#FF4B36"     # Rojo/coral cuando ventas > 0
COLOR_TOTAL_ANUAL = "#85CBDE"        # Celeste permanente en totales por año
COLOR_ALMACEN_15 = "#FF4B36"         # Almacén 15 en rojo
COLOR_COMPRA_RECIENTE = "#53EB49"    # Última compra hace menos de 2 años: verde
COLOR_COMPRA_2_ANIOS = "#FFE85B"     # Última compra > 2 años: amarillo
COLOR_COMPRA_3_ANIOS = "#FF4B36"     # Última compra > 3 años: rojo
COLOR_STOCK_POSITIVO = "#FFADD8E6"     # Stock > 0 en verde
COLOR_PEDIDO_SUGERIDO = "#F9BD90"    # Toda la columna de compra sugerida
COLOR_BORDES = "#B6B6B6"    
COLOR_FORECAST_AUTOMATICO = "#B263FC"  # Líneas finas en todas las celdas

# Distribución aproximada a la imagen de Compras.
ALTO_ENCABEZADO_PX = 160
ALTO_FILAS_PX = 30
ANCHO_MESES_PX = 48
ANCHO_TOTALES_PX = 69
ANCHO_FORECAST_MESES_PX = 50
ANCHO_PREDETERMINADO_PX = 70

# Anchos para campos más importantes o con texto largo.
ANCHOS_PX = {
    "Código de artículo": 150,
    "Descripción del artículo": 70,
    "Número de catálogo de fabricante": 70,
    "Unidad de medida de ventas": 50,
    "Costo promedio del artículo": 70,
    "Almacén predeterminado": 70,
    "Descripción en idioma extranjero": 70,
    "Grupo de artículos": 70,
    "Categoría": 70,
    "Subcategoría": 70,
    "Tipo": 70,
    "Fabricante": 70,
    "Proveedor predeterminado": 70,
    "Ultima fecha de compra": 122,
    "Ultimo precio compra": 105,
    "Total_General": 120,
    "Consumo_promedio": 93,
    "Stock": 80,
    "Monto de inventario": 125,
    "Stock máximo": 90,
    "Meses hasta reorden": 110,
    "Clasificación de reorden": 110,
    "Stock comprometido": 72,
    "Stock solicitado": 72,
    "demanda_proyectada": 115,
    "compra_sugerida": 120,
    "tipo_abastecimiento": 132,
    "segmento_forecast": 120,
    "aplica_forecast_automatico": 112,
    ETIQUETA_DIFERENCIA_NOTA: 112,
    "aplica_forecast_revision_manual": 122,
    "segmento_cluster": 125,
    "familia": 110,
    "best_model": 120,
}


# Si es True, se aumenta un ancho configurado solo cuando el valor numérico
# más largo no cabe. Nunca se reduce el ancho de ANCHOS_PX.
AJUSTAR_ANCHO_NUMEROS = True


def formato_cantidad(valor):
    """Formato Excel: enteros sin decimales; fracciones con dos decimales.

    INPUT: valor numérico de una celda.
    OUTPUT: formato Excel (no modifica el valor almacenado).
    """
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        if float(valor).is_integer():
            return "#,##0"        # Ejemplo: 5082 -> 5,082
    return "#,##0.00"              # Ejemplo: 5.25 -> 5.25


def ancho_columna_px(nombre):
    """Devuelve el ancho de Excel según el tipo de columna."""
    if nombre in ANCHOS_PX:
        return ANCHOS_PX[nombre]
    if PATRON_MES_VENTA.fullmatch(nombre):
        return ANCHO_MESES_PX
    if PATRON_TOTAL_ANUAL.fullmatch(nombre):
        return ANCHO_TOTALES_PX
    if PATRON_MES_FORECAST.fullmatch(nombre):
        return ANCHO_FORECAST_MESES_PX
    return ANCHO_PREDETERMINADO_PX


def _es_si(columna):
    """INPUT: serie booleana/0-1/Sí-No. OUTPUT: serie booleana."""
    return columna.astype(str).str.strip().str.lower().isin(
        {"true", "1", "1.0", "sí", "si", "yes", "y"}
    )


def columnas_ventas_compras(columnas):
    """Ordena las ventas mensuales y el total de cada año disponible en P02."""
    ventas_por_anio = {}
    totales_por_anio = {}
    for columna in columnas:
        if re.fullmatch(r"venta_total_\d{4}", columna):
            totales_por_anio[int(columna[-4:])] = columna
            continue
        fecha = extraer_fecha_desde_columna_venta(columna)
        if fecha is not None:
            ventas_por_anio.setdefault(fecha.year, []).append((fecha.month, columna))

    ventas = []
    for anio in sorted(ventas_por_anio.keys() | totales_por_anio.keys()):
        ventas.extend(
            (columna, f"{MESES[mes - 1][1]}_{anio}", "VENTAS")
            for mes, columna in sorted(ventas_por_anio.get(anio, ()))
        )
        if anio in totales_por_anio:
            ventas.append((totales_por_anio[anio], f"Total_{anio}", "VENTAS"))
    return ventas


def grupos_columnas_compras(encabezados):
    """Recupera los grupos del Excel publicado para una descarga filtrada."""
    grupos = {etiqueta: grupo for _, etiqueta, grupo in COLUMNAS_VISIBLES if etiqueta}
    for nombre in encabezados:
        if PATRON_MES_VENTA.fullmatch(nombre) or PATRON_TOTAL_ANUAL.fullmatch(nombre):
            grupos[nombre] = "VENTAS"
        elif PATRON_MES_FORECAST.fullmatch(nombre):
            grupos[nombre] = "FORECAST"
    return grupos


def consolidar_datos_compras(df_segmentado, resultados_05):
    """INPUT: P02 + resultados P05. OUTPUT: df_compras y mapa colores/grupos."""
    # 2. Preparar fuente completa P02 y predicciones P05.
    base = df_segmentado.copy()
    forecast = resultados_05["df_resultado_final"].copy()
    clave = "codigo_articulo"
    meses_forecast = sorted(
        c for c in forecast.columns if PATRON_MES_FORECAST.fullmatch(c)
    )
    columnas_05 = ["segmento_cluster", "familia", "best_model",
                   "demanda_proyectada", "compra_sugerida"]
    if COLUMNA_DIFERENCIA_NOTA in forecast:
        columnas_05.append(COLUMNA_DIFERENCIA_NOTA)

    for nombre, df in (("Pipeline 02", base), ("Pipeline 05", forecast)):
        if clave not in df:
            raise ValueError(f"{nombre}: falta {clave}.")
        df[clave] = df[clave].astype("string").str.strip()
        if df[clave].isna().any() or df[clave].duplicated().any():
            raise ValueError(f"{nombre}: código de artículo nulo o duplicado.")

    faltantes_05 = [c for c in [*columnas_05, *meses_forecast] if c not in forecast]
    if faltantes_05 or not meses_forecast:
        raise ValueError(f"Pipeline 05 incompleto: {faltantes_05 or 'faltan meses forecast'}")
    if faltantes_base := {"aplica_forecast_automatico", COLUMNA_COBERTURA} - set(base.columns):
        raise ValueError(f"Pipeline 02: faltan columnas {sorted(faltantes_base)}.")

    # 3. LEFT MERGE: conservar todos los artículos del P02.
    # Evitar sufijos _x/_y y utilizar siempre campos de pronóstico del P05.
    base = base.drop(columns=[c for c in [*columnas_05, *meses_forecast] if c in base], errors="ignore")
    if COLUMNA_COBERTURA not in forecast:
        raise ValueError("Pipeline 05 sin horizonte por artículo. Regenera la inferencia antes de exportar Compras.")
    datos_05 = forecast[[clave, COLUMNA_COBERTURA, *columnas_05, *meses_forecast]].rename(
        columns={"compra_sugerida": "pedido_p05", COLUMNA_COBERTURA: "cobertura_p05"}
    )
    tabla = base.merge(datos_05, on=clave, how="left", validate="one_to_one", indicator=True)
    if COLUMNA_DIFERENCIA_NOTA in datos_05:
        tabla[COLUMNA_DIFERENCIA_NOTA] = _es_si(tabla[COLUMNA_DIFERENCIA_NOTA])

    elegible = _es_si(tabla["aplica_forecast_automatico"])
    recibido = tabla["_merge"].eq("both")
    if (recibido & ~elegible).any():
        raise ValueError("Hay artículos del P05 que no aplican a forecast automático según P02.")
    faltan = elegible & ~recibido
    if faltan.any():
        print(f"AVISO: {faltan.sum()} artículos elegibles (aplica forecast automático) no llegaron del P05; pedido 0.")

    # Los meses fuera de cobertura se exportan vacíos. El pedido viene de P05.
    columnas_numericas = [*meses_forecast, "demanda_proyectada", "pedido_p05"]
    tabla[columnas_numericas] = tabla[columnas_numericas].apply(pd.to_numeric, errors="raise")
    evaluados = tabla.loc[recibido]
    cobertura_p02 = pd.to_numeric(evaluados[COLUMNA_COBERTURA], errors="coerce")
    cobertura_p05 = pd.to_numeric(evaluados["cobertura_p05"], errors="coerce")
    if not cobertura_p02.eq(cobertura_p05).all():
        raise ValueError("Las coberturas de P02 y P05 no coinciden. Regenera la inferencia.")
    meses_cubiertos = mascara_meses_cobertura(cobertura_p02, len(meses_forecast))
    predicciones = evaluados[meses_forecast]
    if not np.array_equal(predicciones.notna().to_numpy(), meses_cubiertos):
        raise ValueError("P05 tiene meses ausentes dentro de la cobertura o valores fuera de ella.")
    totales = evaluados[["demanda_proyectada", "pedido_p05"]]
    if totales.isna().any().any() or not np.isfinite(totales.to_numpy(dtype=float)).all():
        raise ValueError("P05 tiene demanda proyectada o pedido ausente/no finito.")
    if evaluados[columnas_numericas].lt(0).any().any() or not np.allclose(
        predicciones.sum(axis=1), totales["demanda_proyectada"]
    ):
        raise ValueError("P05 contiene valores negativos o demanda proyectada inconsistente con la cobertura.")

    tabla["cantidad_sugerida_pedir"] = tabla["pedido_p05"].fillna(0)
    tabla.loc[~elegible, "cantidad_sugerida_pedir"] = 0
    tabla = tabla.drop(columns=["pedido_p05", "cobertura_p05", "_merge"])

    objetivo_historico = tabla["venta_promedio_mensual_24m"] * tabla[COLUMNA_COBERTURA]
    tabla["stock_maximo"] = objetivo_historico.where(~elegible, tabla["demanda_proyectada"])

    alcance = tabla["clasificacion_alcance_inventario_24m"]
    venta_mensual = tabla["venta_promedio_mensual_24m"]
    sin_venta = venta_mensual.eq(0) | (alcance.eq(SIN_STOCK_FISICO) & venta_mensual.lt(0))
    tipo = tabla["tipo_abastecimiento"]
    disponible = tabla["stock_disponible_proyectado"]
    punto_reorden = tabla["punto_stock_reorden"]
    meses_hasta_reorden = tabla["meses_hasta_reorden"]
    stock_regular = tipo.eq("stock_regular")
    articulo_proyecto = tipo.eq("articulo_proyecto")

    tabla["decision_compra"] = np.select(
        [
            alcance.eq("Infinito nuevo"),#1
            alcance.eq("Infinito"),#2
            sin_venta,#3
            stock_regular & disponible.le(0),#4
            stock_regular & disponible.le(punto_reorden),#5
            stock_regular & disponible.gt(punto_reorden) & disponible.lt(tabla["stock_maximo"])
            & meses_hasta_reorden.gt(0) & meses_hasta_reorden.le(tabla[COLUMNA_COBERTURA]),#6
            stock_regular & disponible.gt(tabla["stock_maximo"]),#7
            tipo.eq("stock_puntual"),
            tipo.eq("articulo_proyecto"),
        ],
        [
            "No comprar - infinito nuevo",#1
            "No comprar - infinito",#2
            "No comprar - sin venta 24M",#3
            "Comprar urgentemente - Revisar compra_sugerida (Forecast) - articulo_stock_regular - SIN INVENTARIO",#4
            "Comprar urgentemente - Revisar compra_sugerida (Forecast) - articulo_stock_regular - Stock mínimo alcanzado",#5
            "Revisar compra sugerida (Forecast) - articulo_stock_regular - Por encima del stock mínimo pero menor al stock objetivo de cobertura",#6
            "No comprar - articulo_stock_regular - stock disp. proyectado superior al stock máximo",#7
            "Evaluar compra por revisión manual - articulo_stock_puntual",#8
            "Solo por pedido especial - articulo_proyecto",#9
        ],
        default="No comprar todavía",
    )

    
    #5. CALCULAR TOTAL GENERAL DE VENTAS HISTÓRICAS
   
    columnas_ventas = columnas_ventas_compras(tabla.columns)
    columnas_totales = [
        origen for origen, etiqueta, _ in columnas_ventas if PATRON_TOTAL_ANUAL.fullmatch(etiqueta)
    ]

    # Calcular la suma de ventas de todos los años.
    tabla["total_general"] = (
        tabla[columnas_totales]
        .apply(pd.to_numeric, errors="coerce")
        .fillna(0)
        .sum(axis=1)
    )

    # 5. Resolver solo las columnas visibles y en el orden solicitado.
    config = []

    for origen, etiqueta, grupo in COLUMNAS_VISIBLES:

        if origen == "__VENTAS__":
            config.extend(columnas_ventas)
        elif origen == "__FORECAST__":

            for mes in meses_forecast:
                config.append((mes, mes, grupo))

        # Para las demás columnas, conservamos su configuración.
        else:
            config.append((origen, etiqueta, grupo))

    encabezados = [etiqueta for _, etiqueta, _ in config]
    if len(encabezados) != len(set(encabezados)):
        raise ValueError("COLUMNAS_VISIBLES contiene encabezados repetidos.")

    # Campos realmente ausentes del origen: informar antes de exportar.
    ausentes = [c for c, _, _ in config if c not in tabla]
    criticos = [c for c in ausentes if c not in CAMPOS_OPCIONALES]
    if criticos:
        raise ValueError(f"Faltan columnas configuradas en P02/P05: {criticos}")
    for c in ausentes:
        tabla[c] = pd.NA
    if ausentes:
        print(f"Columnas opcionales sin dato (vacías): {ausentes}")

    df_compras = tabla[[origen for origen, _, _ in config]].copy()
    df_compras.columns = encabezados
    grupos = {etiqueta: grupo for _, etiqueta, grupo in config}
    return df_compras, grupos


def exportar_excel_compras(df_compras, grupos, ruta_salida):
    """Exporta los artículos a Excel, manteniendo los colores y reglas de Compras.

    INPUT:  df_compras (columnas finales), grupos (grupo visual por encabezado).
    PROCESO: escribir celdas, ajustar anchos y aplicar formatos condicionales.
    OUTPUT: ruta del archivo .xlsx.
    """
    ruta_salida = Path(ruta_salida)
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------
    # 1. Crear el Excel y escribir encabezados y artículos.
    # ------------------------------------------------------------
    nombres = list(df_compras.columns)
    total_filas = len(df_compras)
    if not nombres:
        raise ValueError("No hay columnas configuradas para exportar.")

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Compras"
    hoja.sheet_view.showGridLines = False
    hoja.append(nombres)  # Fila 1: encabezados.

    # Configurar zoom inicial de Excel.
    hoja.sheet_view.zoomScale = 100
    hoja.sheet_view.zoomScaleNormal = 100

    # Convertir los valores faltantes a None (celdas vacías).
    datos = df_compras.astype(object).where(pd.notna(df_compras), None).copy()

    # Guardar fechas reales, no cadenas de texto con hora.
    if "Ultima fecha de compra" in datos.columns:
        fechas = pd.to_datetime(datos["Ultima fecha de compra"], errors="coerce")
        datos["Ultima fecha de compra"] = [
            fecha.to_pydatetime() if pd.notna(fecha) else None
            for fecha in fechas
        ]

    # openpyxl permite escribir una fila completa con append().
    for fila in datos.itertuples(index=False, name=None):
        hoja.append([None if pd.isna(valor) else valor for valor in fila])

    # ------------------------------------------------------------
    # 2. Configurar alto de filas, anchos y encabezados.
    # ------------------------------------------------------------
    hoja.row_dimensions[1].height = pixels_to_points(ALTO_ENCABEZADO_PX)
    for fila_excel in range(2, total_filas + 2):
        hoja.row_dimensions[fila_excel].height = pixels_to_points(ALTO_FILAS_PX)

    for j, nombre in enumerate(nombres, start=1):
        letra = get_column_letter(j)

        # Los anchos están configurados en píxeles, pero openpyxl utiliza caracteres.
        # La conversión es aproximada porque depende de la fuente de Excel.
        ancho_px = ancho_columna_px(nombre)

        if AJUSTAR_ANCHO_NUMEROS and pd.api.types.is_numeric_dtype(df_compras[nombre]):
            # Ajustar solamente columnas numéricas para evitar #### con números grandes.
            # Se limita a 210 px para mantener un reporte compacto.
            muestra = pd.to_numeric(df_compras[nombre], errors="coerce").dropna()
            if not muestra.empty and muestra.notna().sum() >= len(df_compras[nombre].dropna()) * 0.8:
                # Calcular espacio según cómo se mostrará cada número en Excel.
                longitud = max(
                    len(f"{valor:,.0f}" if float(valor).is_integer() else f"{valor:,.2f}")
                    for valor in muestra
                )
                ancho_px = min(210, max(ancho_px, longitud * 7 + 18))

        hoja.column_dimensions[letra].width = max(1, (ancho_px - 5) / 7)

        encabezado = hoja.cell(row=1, column=j)
        encabezado.fill = PatternFill(
            fill_type="solid",
            fgColor=COLORES[grupos[nombre]].lstrip("#")
        )
        encabezado.font = Font(bold=True, color="111827")
        encabezado.alignment = Alignment(
            horizontal="center", vertical="bottom", wrap_text=True
        )

    # Bordes finos para TODAS las celdas, incluidos los encabezados.
    borde = Border(
        left=Side(style="thin", color=COLOR_BORDES.lstrip("#")),
        right=Side(style="thin", color=COLOR_BORDES.lstrip("#")),
        top=Side(style="thin", color=COLOR_BORDES.lstrip("#")),
        bottom=Side(style="thin", color=COLOR_BORDES.lstrip("#")),
    )
    for fila in hoja.iter_rows(min_row=1, max_row=total_filas + 1,
                               min_col=1, max_col=len(nombres)):
        for celda in fila:
            celda.border = borde

    hoja.freeze_panes = "A2"  # Mantener los títulos visibles al bajar.

    # ------------------------------------------------------------
    # 3. Aplicar formato numérico y colores base a las celdas.
    # ------------------------------------------------------------
    for j, nombre in enumerate(nombres, start=1):
        es_total = bool(PATRON_TOTAL_ANUAL.fullmatch(nombre)) or nombre == "Total_General"
        es_pedido = nombre == "compra_sugerida"


        # Los totales tienen fondo celeste; la compra sugerida, naranja.
        if es_total or es_pedido:
            color_fondo = COLOR_TOTAL_ANUAL if es_total else COLOR_PEDIDO_SUGERIDO
            relleno = PatternFill(fill_type="solid", fgColor=color_fondo.lstrip("#"))
            hoja.cell(row=1, column=j).fill = relleno
        else:
            relleno = None

        for fila_excel in range(2, total_filas + 2):
            celda = hoja.cell(row=fila_excel, column=j)

            if nombre == "Ultima fecha de compra":
                celda.number_format = "dd/mm/yyyy"
            elif nombre in {
                "Costo promedio del artículo", "Ultimo precio compra", "Consumo_promedio",
                "Monto de inventario",
            }:
                celda.number_format = "#,##0.00"
            elif grupos[nombre] in {"VENTAS", "FORECAST", "INVENTARIO", "PEDIDO"}:
                # Entero: 5,082 | Con fracción: 5,082.50 (sin punto colgante).
                celda.number_format = formato_cantidad(celda.value)

            if relleno is not None:
                celda.fill = relleno

            # Pintar los valores YA existentes, sin depender de que Excel
            # recalcule las reglas condicionales al abrir el archivo.
            valor = celda.value
            es_numero = isinstance(valor, (int, float)) and not isinstance(valor, bool)
            if es_numero and valor > 0:
                if (es_total or
                    PATRON_MES_VENTA.fullmatch(nombre)):
                    celda.fill = PatternFill("solid", fgColor=COLOR_VENTA_POSITIVA.lstrip("#"))
                elif nombre == "Stock":
                    celda.fill = PatternFill("solid", fgColor=COLOR_STOCK_POSITIVO.lstrip("#"))

            if nombre == "Almacén predeterminado" and str(valor).strip() in {"15", "15.0"}:
                celda.fill = PatternFill("solid", fgColor=COLOR_ALMACEN_15.lstrip("#"))

            if nombre == "Ultima fecha de compra" and isinstance(valor, (datetime, date)):
                hoy = pd.Timestamp.today().normalize()
                fecha_compra = pd.Timestamp(valor)
                if fecha_compra < hoy - pd.DateOffset(years=3):
                    celda.fill = PatternFill("solid", fgColor=COLOR_COMPRA_3_ANIOS.lstrip("#"))
                elif fecha_compra < hoy - pd.DateOffset(years=2):
                    celda.fill = PatternFill("solid", fgColor=COLOR_COMPRA_2_ANIOS.lstrip("#"))
                else:
                    # Última compra dentro de los dos años más recientes.
                    celda.fill = PatternFill("solid", fgColor=COLOR_COMPRA_RECIENTE.lstrip("#"))

            
            if nombre == "metodología de reabastecimiento":
                if str(celda.value).strip().lower() == "por_forecast_automatico":
                    celda.fill = PatternFill("solid", 
                                         fgColor=COLOR_FORECAST_AUTOMATICO.lstrip("#"))

    # ------------------------------------------------------------
    # 4. Formato condicional: Excel actualiza el color según el valor.
    #    Se aplica a cada columna completa, sin recorrer fila por fila.
    # ------------------------------------------------------------
    if total_filas:
        for j, nombre in enumerate(nombres, start=1):
            letra = get_column_letter(j)
            rango = f"{letra}2:{letra}{total_filas + 1}"

            def agregar_regla(formula, color):
                """Agregar un relleno condicional a la columna actual."""
                hoja.conditional_formatting.add(
                    rango,
                    FormulaRule(
                        formula=[formula],
                        fill=PatternFill(fill_type="solid", fgColor=color.lstrip("#")),
                    ),
                )

            # Totales: celeste por defecto; rojo cuando existe una venta positiva.
            if PATRON_TOTAL_ANUAL.fullmatch(nombre) or nombre == "Total_General":
                agregar_regla(f"AND(ISNUMBER({letra}2),{letra}2>0)", COLOR_VENTA_POSITIVA)
                agregar_regla(f"OR({letra}2=0,{letra}2=\"\")", COLOR_TOTAL_ANUAL)

            # Bodega 15: rojo (tanto si Excel la representa como 15 o "15").
            elif nombre == "Almacén predeterminado":
                agregar_regla(f'OR({letra}2=15,{letra}2="15")', COLOR_ALMACEN_15)

            elif (
                nombre in ("Stock disponible proyectado", "Clasificación de reorden")
                and "Clasificación de reorden" in nombres
            ):
                letra_clasificacion = get_column_letter(nombres.index("Clasificación de reorden") + 1)
                clasificacion = f"${letra_clasificacion}2"
                reglas_reorden = (
                    (f'{clasificacion}="Urgente - por debajo del punto de reorden"', "FFFF4B36"),
                    (f'{clasificacion}="En punto de reorden"', "FFFFA94D"),
                    (f'{clasificacion}="Próximo a reorden en hasta 1 mes"', "FFFFE85B"),
                    (f'{clasificacion}="Próximo a reorden en más de 1 y hasta 2 meses"', "FFC6EFCE"),
                    (
                        f'OR({clasificacion}="Próximo a reorden en más de 2 y hasta 3 meses",'
                        f'{clasificacion}="Reorden en más de 3 meses")',
                        "FF63BE7B",
                    ),
                )
                for formula, color in reglas_reorden:
                    hoja.conditional_formatting.add(
                        rango,
                        FormulaRule(
                            formula=[formula],
                            fill=PatternFill(fill_type="solid", fgColor=color, bgColor=color),
                        ),
                    )

            # FORMATO CONDICIONAL: FORECAST AUTOMÁTICO
            elif nombre == "metodología de reabastecimiento":

                hoja.conditional_formatting.add(
                    rango,
                    FormulaRule(
                        formula=[f'{letra}2="por_forecast_automatico"'],
                        fill=PatternFill(
                            fill_type="solid",
                            fgColor=COLOR_FORECAST_AUTOMATICO.lstrip("#"))
                            ),
                    )

            # Fecha última compra: rojo >3 años; amarillo entre 2 y 3;
            # verde para compras realizadas dentro de los 2 últimos años.
            elif nombre == "Ultima fecha de compra":
                agregar_regla(
                    f"AND(ISNUMBER({letra}2),{letra}2<EDATE(TODAY(),-36))",
                    COLOR_COMPRA_3_ANIOS,
                )
                agregar_regla(
                    f"AND(ISNUMBER({letra}2),{letra}2<EDATE(TODAY(),-24),"
                    f"{letra}2>=EDATE(TODAY(),-36))",
                    COLOR_COMPRA_2_ANIOS,
                )
                agregar_regla(
                    f"AND(ISNUMBER({letra}2),{letra}2>=EDATE(TODAY(),-24))",
                    COLOR_COMPRA_RECIENTE,
                )

            # Meses históricos: rojo cuando se vendió alguna cantidad.
            elif re.fullmatch(r"(?:Ene|Feb|Mar|Abr|May|Jun|Jul|Ago|Sep|Oct|Nov|Dic)_\d{4}", nombre):
                agregar_regla(f"AND(ISNUMBER({letra}2),{letra}2>0)", COLOR_VENTA_POSITIVA)
                agregar_regla(f"OR({letra}2=0,{letra}2=\"\")", "#FFFFFF")

            # Stock disponible en mano: verde si es positivo.
            elif nombre == "Stock":
                agregar_regla(f"AND(ISNUMBER({letra}2),{letra}2>0)", COLOR_STOCK_POSITIVO)
                agregar_regla(f"OR({letra}2=0,{letra}2=\"\")", "#FFFFFF")

        # Tabla con filtros. Sin estilo automático para respetar nuestros colores.
        ultima_letra = get_column_letter(len(nombres))
        tabla_excel = Table(displayName="TablaCompras", ref=f"A1:{ultima_letra}{total_filas + 1}")
        tabla_excel.tableStyleInfo = TableStyleInfo(
            name=None, showFirstColumn=False, showLastColumn=False,
            showRowStripes=False, showColumnStripes=False,
        )
        hoja.add_table(tabla_excel)
    else:
        # Si no hay artículos, al menos permitir filtrar los encabezados.
        hoja.auto_filter.ref = f"A1:{get_column_letter(len(nombres))}1"

# ============================================================
# 5. APLICAR ANCHOS DEFINITIVOS A LAS COLUMNAS
# INPUT: nombres, ANCHOS_PX y ancho_columna_px()
# OUTPUT: Anchos configurados en el archivo Excel
# ============================================================

    for j, nombre in enumerate(nombres, start=1):

        # 1. Obtener la letra de la columna.
        letra = get_column_letter(j)

        # 2. Obtener el ancho configurado en píxeles.
        ancho_px = ancho_columna_px(nombre)

        # 3. Convertir a unidades de ancho de Excel.
        ancho_excel = (ancho_px - 5) / 7

        # 4. Asignar el ancho definitivo.
        dimension = hoja.column_dimensions[letra]
        dimension.width = ancho_excel

        # 5. Desactivar cualquier solicitud de autoajuste.
        dimension.bestFit = False

        print(
            f"{letra} | {nombre} | "
            f"Configurado: {ancho_px} px | "
            f"Guardado: {dimension.width:.3f}"
        )

# ============================================================
# 6. GUARDAR ARCHIVO
# ============================================================

   

    libro.save(ruta_salida)
# ============================================================
# 7. Validar que el archivo guardado mantiene los anchos configurados.
# ============================================================
    libro_revision = load_workbook(ruta_salida)
    hoja_revision = libro_revision["Compras"]

    for j, nombre in enumerate(nombres, start=1):

        letra = get_column_letter(j)

        ancho_esperado = (ancho_columna_px(nombre) - 5) / 7
        ancho_guardado = hoja_revision.column_dimensions[letra].width

        if abs(ancho_esperado - ancho_guardado) > 0.01:
            print(
                f"ERROR {letra}: "
                f"Esperado {ancho_esperado:.3f}, "
                f"Guardado {ancho_guardado:.3f}"
            )

    libro_revision.close()
    print(f"Reporte exportado correctamente: {ruta_salida}")
    return ruta_salida


def generar_reporte_compras(df_segmentado, resultados_05, ruta_salida):
    """INPUT: P02 + resultados P05. OUTPUT: (df_compras, ruta_excel)."""
    df_compras, grupos = consolidar_datos_compras(df_segmentado, resultados_05)
    ruta_excel = exportar_excel_compras(df_compras, grupos, ruta_salida)
    print(f"Reporte de Compras exportado: {len(df_compras):,} artículos -> {ruta_excel}")
    return df_compras, ruta_excel

