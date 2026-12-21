
"""Pipeline 07: lectura y transformación del reporte de Compras a documentos JSON."""

from datetime import date, datetime
import json
from pathlib import Path
import re

from openpyxl import load_workbook


# ============================================================
# 1. CONFIGURACIÓN DE COLUMNAS
# ============================================================

HOJA = "Compras"

# Encabezado del Excel: nombre del campo en el documento JSON.
CAMPOS_IDENTIFICACION = {
    "Código de artículo": "codigo_articulo",
    "Descripción del artículo": "descripcion_articulo",
    "Unidad de medida de ventas": "unidad_medida_ventas",
    "Almacén predeterminado": "almacen_predeterminado",
    "Grupo de artículos": "grupo_articulos",
    "Fabricante": "fabricante",
    "Ultima fecha de compra": "ultima_fecha_compra",
    "Ultimo precio compra": "ultimo_precio_compra",
}

CAMPOS_RESULTADOS = {
    "Total_General": "total_general",
    "venta promedio mensual 24m": "venta_promedio_mensual_24m",
    "lead time en meses": "lead_time_meses",
    "factor de seguridad en meses": "factor_seguridad_meses",
    "punto stock mínimo": "punto_stock_minimo",
    "Stock disponible proyectado": "stock_disponible_proyectado",
    "Stock máximo": "stock_maximo",
    "Stock": "stock",
    "Monto de inventario": "monto_inventario",
    "alcance de inventario en meses": "alcance_inventario_meses",
    "Meses hasta reorden": "meses_hasta_reorden",
    "clasificación alcance inventario 24m": "clasificacion_alcance_inventario_24m",
    "perfil de demanda": "perfil_demanda",
    "metodología de reabastecimiento": "metodologia_reabastecimiento",
    "demanda_proyectada": "demanda_proyectada",
    "compra_sugerida": "compra_sugerida",
    "best_model": "best_model",
}


# ============================================================
# 2. LEER Y VALIDAR EL EXCEL DEL PIPELINE 06
#
# INPUT:
#   ruta_reporte: ubicación del Excel del Pipeline 06.
#
# PROCESS:
#   Validar archivo, encabezados, códigos y errores de Excel.
#   Seleccionar las columnas necesarias para PostgreSQL.
#
# OUTPUT:
#   columnas_anuales: columnas Total_YYYY encontradas.
#   registros: lista de diccionarios con los datos originales.
# ============================================================

def leer_resumen(ruta_reporte):

    ruta_reporte = Path(ruta_reporte)

    # Validar que el archivo exista.
    if not ruta_reporte.is_file():
        raise FileNotFoundError(
            f"No se encontró el reporte: {ruta_reporte}"
        )

    libro = load_workbook(
        ruta_reporte,
        read_only=True,
        data_only=True
    )

    try:

        # Validar que exista la hoja esperada.
        if HOJA not in libro.sheetnames:
            raise ValueError(
                f"No se encontró la hoja '{HOJA}'."
            )

        hoja = libro[HOJA]
        filas = hoja.iter_rows()

        # Leer los encabezados de la primera fila.
        encabezados = [
            celda.value
            for celda in next(filas, ())
        ]

        # Detectar dinámicamente las ventas totales por año.
        columnas_anuales = sorted({
            nombre
            for nombre in encabezados
            if isinstance(nombre, str)
            and re.fullmatch(r"Total_[0-9]{4}", nombre)
            and int(nombre[-4:]) >= 2024
        })

        # Definir las columnas que utilizaremos del Excel.
        columnas = [
            *CAMPOS_IDENTIFICACION,
            *columnas_anuales,
            *CAMPOS_RESULTADOS,
        ]

        # Las columnas de ventas 2024–2026 son obligatorias.
        obligatorias = set(columnas) | {
            "Total_2024",
            "Total_2025",
            "Total_2026",
        }

        # Verificar que cada encabezado aparezca exactamente una vez.
        invalidas = sorted(
            nombre
            for nombre in obligatorias
            if encabezados.count(nombre) != 1
        )

        if invalidas:
            raise ValueError(
                "Encabezados ausentes o duplicados: "
                + ", ".join(invalidas)
            )

        # Identificar las posiciones de las columnas seleccionadas.
        indices = [
            encabezados.index(nombre)
            for nombre in columnas
        ]

        registros = []
        codigos = set()

        # Recorrer los artículos del reporte.
        for numero_fila, fila in enumerate(filas, start=2):

            celdas = [
                fila[indice]
                for indice in indices
            ]

            # Ignorar filas completamente vacías.
            if all(celda.value is None for celda in celdas):
                continue

            # Detectar errores almacenados en Excel.
            for celda in celdas:
                if celda.data_type == "e":
                    raise ValueError(
                        f"Error de Excel en {celda.coordinate}."
                    )

            valores = [
                celda.value
                for celda in celdas
            ]

            # Obtener el código del artículo como texto.
            codigo = (
                str(valores[0]).strip()
                if valores[0] is not None
                else ""
            )

            # Conservar ceros iniciales cuando Excel los define
            # mediante un formato numérico como 000000.
            formato_codigo = celdas[0].number_format or ""

            if (
                isinstance(valores[0], int)
                and re.fullmatch(r"0+", formato_codigo)
            ):
                codigo = codigo.zfill(len(formato_codigo))

            # Evitar códigos vacíos o duplicados.
            if not codigo:
                raise ValueError(
                    f"Código vacío en la fila {numero_fila}."
                )

            if codigo in codigos:
                raise ValueError(
                    f"Código duplicado '{codigo}' "
                    f"en la fila {numero_fila}."
                )

            codigos.add(codigo)
            valores[0] = codigo

            # Crear un diccionario con los encabezados originales.
            registro = dict(zip(columnas, valores))

            # Normalizar la fecha de última compra.
            fecha = registro["Ultima fecha de compra"]

            if isinstance(fecha, datetime):
                registro["Ultima fecha de compra"] = fecha.date()

            registros.append(registro)

    finally:
        libro.close()

    # Evitar publicar un conjunto vacío de artículos.
    if not registros:
        raise ValueError(
            "El reporte de Compras no contiene artículos."
        )

    return columnas_anuales, registros


# ============================================================
# 3. CONSTRUIR DOCUMENTOS JSON
#
# INPUT:
#   registros: artículos extraídos del Excel.
#   columnas_anuales: columnas Total_YYYY.
#
# PROCESS:
#   Renombrar campos, agrupar ventas anuales y convertir fechas.
#   Validar que todos los valores sean compatibles con JSON.
#
# OUTPUT:
#   documentos: lista de diccionarios Python para PostgreSQL.
# ============================================================

def construir_documentos(registros, columnas_anuales):

    documentos = []

    for registro in registros:

        # Crear los campos de identificación.
        identificacion = {
            clave: registro[nombre]
            for nombre, clave in CAMPOS_IDENTIFICACION.items()
        }

        # Agrupar las ventas anuales en un diccionario.
        ventas_anuales = {
            nombre[-4:]: registro[nombre]
            for nombre in columnas_anuales
        }

        # Crear los campos de resultados del análisis.
        resultados = {
            clave: registro[nombre]
            for nombre, clave in CAMPOS_RESULTADOS.items()
        }

        # Consolidar un documento por artículo.
        documento = {
            **identificacion,
            "ventas_anuales": ventas_anuales,
            **resultados,
        }

        # Convertir la fecha a un formato compatible con JSON.
        fecha = documento["ultima_fecha_compra"]

        if isinstance(fecha, (date, datetime)):
            documento["ultima_fecha_compra"] = fecha.isoformat()

        # Verificar que el documento sea serializable como JSON.
        try:
            json.dumps(
                documento,
                ensure_ascii=False,
                allow_nan=False
            )

        except (TypeError, ValueError) as error:
            raise ValueError(
                "Documento JSON inválido para el artículo "
                f"{documento['codigo_articulo']}: {error}"
            ) from error

        documentos.append(documento)

    return documentos
