
"""
PIPELINE 07 - PUBLICACIÓN DE COMPRAS ENRIQUECIDAS

INPUT:
    1. Reporte de Compras del Pipeline 06 (Excel).
    2. Información comercial de SAP Business One (SQL Server).

PROCESS:
    1. Leer el reporte original de Compras.
    2. Construir los documentos base de PostgreSQL.
    3. Consultar las ventas netas de los últimos 24 meses.
    4. Obtener el Top 3 de clientes por facturación neta.
    5. Realizar LEFT MERGE por código de artículo.
    6. Añadir las 25 columnas comerciales al Excel.
    7. Incorporar las 25 claves comerciales al JSON plano.
    8. Validar los resultados.
    9. Publicar la nueva fotografía en PostgreSQL Render.
   10. Guardar el Excel enriquecido.

OUTPUT:
    forecast_app/data/output/reporte_compras_enriquecido.xlsx

    PostgreSQL Render:
        compras_articulos
            codigo_articulo
            datos (JSONB)
            fecha_carga

NOTA:
    Los datos comerciales no se guardan anidados dentro
    de un objeto informacion_comercial.

    El reporte original del Pipeline 06 no se modifica.
"""

import json
import os
import tempfile

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

from .transformacion import (
    leer_resumen,
    construir_documentos,
)

from .consulta_comercial import (
    consultar_ventas_clientes,
)

from .enriquecimiento_comercial import (
    COLUMNAS_COMERCIALES,
    resumir_informacion_comercial,
    informacion_comercial_vacia,
)

from .conexion_bd import (
    conectar_bd,
)

from .repositorio_compras import (
    crear_tabla,
    cargar_documentos,
    validar_carga,
)


# ============================================================
# 1. CONFIGURACIÓN DE RUTAS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

RUTA_OUTPUT = (
    PROJECT_ROOT
    / "forecast_app"
    / "data"
    / "output"
)

# Archivo original del Pipeline 06.
RUTA_REPORTE = (
    RUTA_OUTPUT
    / "reporte_compras_final.xlsx"
)

# Archivo enriquecido generado por el Pipeline 07.
RUTA_REPORTE_ENRIQUECIDO = (
    RUTA_OUTPUT
    / "reporte_compras_enriquecido.xlsx"
)

# Encabezado original de la columna llave en Excel.
COLUMNA_CODIGO_EXCEL = "Código de artículo"

# Nombre normalizado para PostgreSQL.
COLUMNA_CODIGO_JSON = "codigo_articulo"


# ============================================================
# 2. VALIDAR IDENTIFICADORES DE ARTÍCULOS
#
# INPUT:
#   DataFrame y columna que contiene el código de artículo.
#
# PROCESS:
#   Verificar nulos, códigos vacíos y duplicados.
#
# OUTPUT:
#   DataFrame con los códigos normalizados.
# ============================================================

def validar_codigos(df, columna):

    if columna not in df.columns:
        raise ValueError(
            f"No se encontró la columna '{columna}'."
        )

    df = df.copy()

    df[columna] = (
        df[columna]
        .astype("string")
        .str.strip()
    )

    if (
        df[columna].isna().any()
        or df[columna].eq("").any()
    ):
        raise ValueError(
            f"Existen códigos vacíos en '{columna}'."
        )

    if df[columna].duplicated().any():

        ejemplos = (
            df.loc[
                df[columna].duplicated(),
                columna
            ]
            .head(5)
            .tolist()
        )

        raise ValueError(
            f"Se encontraron artículos duplicados "
            f"en '{columna}': {ejemplos}"
        )

    return df


# ============================================================
# 3. LEFT MERGE DE INFORMACIÓN COMERCIAL
#
# INPUT:
#   df_base:
#       DataFrame original de Compras.
#
#   df_comercial:
#       DataFrame con las 25 columnas comerciales.
#
#   columna_codigo_base:
#       Nombre de la columna identificadora de df_base.
#
# PROCESS:
#   - Normalizar identificadores.
#   - Conservar todos los artículos de Compras.
#   - Agregar al final las columnas comerciales.
#   - Completar artículos sin información comercial.
#
# OUTPUT:
#   DataFrame enriquecido y estadísticas del merge.
# ============================================================

def enriquecer_dataframe(
    df_base,
    df_comercial,
    columna_codigo_base,
):

    df_base = validar_codigos(
        df_base,
        columna_codigo_base
    )

    df_comercial = validar_codigos(
        df_comercial,
        COLUMNA_CODIGO_JSON
    )

    # Preservar exactamente el orden de columnas originales.
    columnas_originales = df_base.columns.tolist()

    # Verificar que no haya conflictos de nombres.
    conflictos = (
        set(columnas_originales)
        & set(COLUMNAS_COMERCIALES)
    )

    if conflictos:
        raise ValueError(
            "El reporte base ya contiene columnas comerciales: "
            + ", ".join(sorted(conflictos))
        )

    # Verificar que el resumen comercial tenga todas las
    # columnas esperadas y no incorpore campos inesperados.
    columnas_esperadas = [
        COLUMNA_CODIGO_JSON,
        *COLUMNAS_COMERCIALES
    ]

    if list(df_comercial.columns) != columnas_esperadas:
        raise ValueError(
            "El DataFrame comercial no tiene el esquema "
            "esperado de 26 columnas."
        )

    # Si Excel usa el encabezado original, renombrar
    # únicamente la llave del DataFrame comercial.
    if columna_codigo_base != COLUMNA_CODIGO_JSON:

        df_comercial_merge = df_comercial.rename(
            columns={
                COLUMNA_CODIGO_JSON: columna_codigo_base
            }
        )

    else:

        df_comercial_merge = df_comercial

    # ========================================================
    # LEFT MERGE
    # ========================================================

    df_enriquecido = df_base.merge(
        df_comercial_merge,
        on=columna_codigo_base,
        how="left",
        validate="one_to_one",
        indicator=True,
        sort=False
    )

    coincidencias = int(
        (df_enriquecido["_merge"] == "both").sum()
    )

    sin_comercial = (
        df_enriquecido["_merge"] == "left_only"
    )

    # ========================================================
    # RELLENAR ARTÍCULOS SIN INFORMACIÓN COMERCIAL
    # ========================================================

    valores_vacios = informacion_comercial_vacia()

    for columna in COLUMNAS_COMERCIALES:

        # Solo rellenar artículos SIN coincidencia.
        # No modificar valores nulos legítimos de filas
        # que sí tienen datos, por ejemplo correos faltantes.
        if sin_comercial.any():

            df_enriquecido.loc[
                sin_comercial,
                columna
            ] = valores_vacios[columna]

    # Eliminar la columna técnica del merge.
    df_enriquecido = df_enriquecido.drop(
        columns="_merge"
    )

    # ========================================================
    # CONSERVAR ORDEN ORIGINAL + 25 COLUMNAS COMERCIALES
    # ========================================================

    columnas_finales = (
        columnas_originales
        + COLUMNAS_COMERCIALES
    )

    df_enriquecido = df_enriquecido[
        columnas_finales
    ]

    # ========================================================
    # VALIDACIONES
    # ========================================================

    if len(df_enriquecido) != len(df_base):
        raise ValueError(
            "El merge alteró la cantidad de artículos."
        )

    if list(df_enriquecido.columns) != columnas_finales:
        raise ValueError(
            "El orden final de columnas es incorrecto."
        )

    if not df_enriquecido[
        columna_codigo_base
    ].reset_index(drop=True).equals(
        df_base[
            columna_codigo_base
        ].reset_index(drop=True)
    ):
        raise ValueError(
            "El merge alteró el orden de los artículos."
        )

    estadisticas = {
        "articulos_base": len(df_base),
        "articulos_con_comercial": coincidencias,
        "articulos_sin_comercial": int(
            sin_comercial.sum()
        ),
    }

    return df_enriquecido, estadisticas


# ============================================================
# 4. CONVERTIR VALORES A TIPOS JSON COMPATIBLES
#
# INPUT:
#   Valores procedentes de Excel, pandas y SQL Server.
#
# PROCESS:
#   Convertir fechas, decimales, nulos y tipos de numpy
#   a valores compatibles con JSON.
#
# OUTPUT:
#   Valores serializables sin NaN ni Infinity.
# ============================================================

def convertir_valor_json(valor):

    if isinstance(valor, dict):
        return {
            str(clave): convertir_valor_json(dato)
            for clave, dato in valor.items()
        }

    if isinstance(valor, (list, tuple)):
        return [
            convertir_valor_json(dato)
            for dato in valor
        ]

    if valor is None:
        return None

    if isinstance(valor, (datetime, date, pd.Timestamp)):
        return valor.isoformat()

    if isinstance(valor, Decimal):
        return float(valor)

    if isinstance(valor, float):
        if not pd.notna(valor) or not (
            float("-inf") < valor < float("inf")
        ):
            return None

        return valor

    # Manejar valores escalares de pandas / numpy.
    if hasattr(valor, "item"):
        try:
            valor = valor.item()
        except (ValueError, TypeError, AttributeError):
            pass

    if isinstance(valor, float):
        if not (
            float("-inf") < valor < float("inf")
        ):
            return None

    # Manejar pd.NA, NaT y otros nulos escalares.
    if not isinstance(valor, (dict, list, tuple)):
        try:
            if pd.isna(valor):
                return None
        except (TypeError, ValueError):
            pass

    return valor


# ============================================================
# 5. PREPARAR DOCUMENTOS JSONB PLANOS
#
# INPUT:
#   df_json_enriquecido:
#       Campos base normalizados del Pipeline 06
#       + 25 campos comerciales planos.
#
# PROCESS:
#   Convertir tipos de datos, validar códigos y JSON.
#
# OUTPUT:
#   Lista de diccionarios compatibles con PostgreSQL JSONB.
# ============================================================

def preparar_documentos_json(df_json_enriquecido):

    documentos = []

    for registro in df_json_enriquecido.to_dict(
        orient="records"
    ):

        documento = convertir_valor_json(
            registro
        )

        codigo = documento.get(
            COLUMNA_CODIGO_JSON
        )

        if not codigo:
            raise ValueError(
                "Se encontró un documento sin código de artículo."
            )

        if "informacion_comercial" in documento:
            raise ValueError(
                "Se encontró la estructura comercial anidada "
                f"en el artículo {codigo}."
            )

        # Validar que existan las 25 claves comerciales.
        faltantes = [
            columna
            for columna in COLUMNAS_COMERCIALES
            if columna not in documento
        ]

        if faltantes:
            raise ValueError(
                f"Faltan columnas comerciales en {codigo}: "
                f"{faltantes}"
            )

        # Validar serialización estricta.
        try:
            json.dumps(
                documento,
                ensure_ascii=False,
                allow_nan=False
            )

        except (TypeError, ValueError) as error:

            raise ValueError(
                f"JSON inválido para {codigo}: {error}"
            ) from error

        documentos.append(documento)

    return documentos


# ============================================================
# 6. GENERAR EL EXCEL EN UN ARCHIVO TEMPORAL
#
# INPUT:
#   DataFrame enriquecido con columnas originales y
#   comerciales en el orden esperado.
#
# OUTPUT:
#   Ruta de un Excel temporal válido.
#
# El archivo definitivo se reemplaza solamente después
# de publicar correctamente en PostgreSQL.
# ============================================================

def preparar_excel_enriquecido(df_enriquecido):

    RUTA_OUTPUT.mkdir(
        parents=True,
        exist_ok=True
    )

    # Crear un temporal en el mismo directorio de destino.
    with tempfile.NamedTemporaryFile(
        prefix=".reporte_compras_enriquecido_",
        suffix=".xlsx",
        dir=RUTA_OUTPUT,
        delete=False
    ) as temporal:

        ruta_temporal = Path(
            temporal.name
        )

    try:

        # Preservar nombres y orden de columnas.
        df_enriquecido.to_excel(
            ruta_temporal,
            index=False,
            sheet_name="Compras",
            engine="openpyxl"
        )

        # Comprobar que el archivo fue generado.
        if (
            not ruta_temporal.is_file()
            or ruta_temporal.stat().st_size == 0
        ):
            raise ValueError(
                "No se generó correctamente el Excel enriquecido."
            )

        return ruta_temporal

    except Exception:

        ruta_temporal.unlink(
            missing_ok=True
        )

        raise


# ============================================================
# 7. ORQUESTADOR PRINCIPAL
#
# INPUT:
#   motor_sql_server:
#       Motor SQLAlchemy de conexión a SAP Business One.
#
# PROCESS:
#   Leer reporte -> Consultar SAP -> Consolidar Top 3 ->
#   LEFT MERGE -> Preparar Excel y JSON -> Publicar Render.
#
# OUTPUT:
#   Excel enriquecido y registros JSONB publicados.
# ============================================================

def main(motor_sql_server):

    # ========================================================
    # PASO 1: LEER REPORTE DE COMPRAS DEL PIPELINE 06
    # ========================================================

    print("\n[1/8] Leyendo reporte de Compras...")

    if not RUTA_REPORTE.is_file():
        raise FileNotFoundError(
            f"No se encontró el reporte: {RUTA_REPORTE}"
        )

    columnas_anuales, registros = leer_resumen(
        RUTA_REPORTE
    )

    if not registros:
        raise ValueError(
            "El reporte de Compras no contiene artículos."
        )

    # Versión original para generar el Excel.
    # Conserva nombres y orden de columnas del reporte.
    df_base_excel = pd.DataFrame(
        registros
    )

    # Versión normalizada para PostgreSQL.
    # Mantiene las transformaciones de transformacion.py.
    documentos_base = construir_documentos(
        registros,
        columnas_anuales
    )

    df_base_json = pd.DataFrame(
        documentos_base
    )

    if len(df_base_excel) != len(df_base_json):
        raise ValueError(
            "La versión Excel y la versión JSON "
            "tienen diferente cantidad de artículos."
        )

    print(
        f"Artículos originales: "
        f"{len(df_base_excel):,}"
    )

    # ========================================================
    # PASO 2: CONSULTAR INFORMACIÓN COMERCIAL DE SAP
    # ========================================================

    print("\n[2/8] Consultando ventas y clientes en SAP...")

    with motor_sql_server.connect() as conexion_sql_server:

        df_ventas = consultar_ventas_clientes(
            conexion_sql_server
        )

    print(
        f"Combinaciones artículo-cliente: "
        f"{len(df_ventas):,}"
    )

    # ========================================================
    # PASO 3: CALCULAR TOP 3 CLIENTES POR ARTÍCULO
    # ========================================================

    print("\n[3/8] Consolidando información comercial...")

    df_comercial = resumir_informacion_comercial(
        df_ventas
    )

    print(
        f"Artículos comerciales: "
        f"{len(df_comercial):,}"
    )

    # ========================================================
    # PASO 4: LEFT MERGE CON EL REPORTE ORIGINAL
    # ========================================================

    print("\n[4/8] Enriqueciendo el reporte Excel...")

    df_excel_enriquecido, estadisticas_excel = (
        enriquecer_dataframe(
            df_base=df_base_excel,
            df_comercial=df_comercial,
            columna_codigo_base=COLUMNA_CODIGO_EXCEL
        )
    )

    # ========================================================
    # PASO 5: LEFT MERGE CON DOCUMENTOS PARA JSONB
    # ========================================================

    print("\n[5/8] Preparando los documentos JSONB planos...")

    df_json_enriquecido, estadisticas_json = (
        enriquecer_dataframe(
            df_base=df_base_json,
            df_comercial=df_comercial,
            columna_codigo_base=COLUMNA_CODIGO_JSON
        )
    )

    # Confirmar que las dos versiones tienen la misma
    # población y las mismas coincidencias comerciales.
    if estadisticas_excel != estadisticas_json:
        raise ValueError(
            "El Excel y el JSONB no coinciden "
            "en la población comercial."
        )

    codigos_excel = (
        df_excel_enriquecido[COLUMNA_CODIGO_EXCEL]
        .astype(str)
        .tolist()
    )

    codigos_json = (
        df_json_enriquecido[COLUMNA_CODIGO_JSON]
        .astype(str)
        .tolist()
    )

    if codigos_excel != codigos_json:
        raise ValueError(
            "Los artículos del Excel y JSONB "
            "no coinciden en código u orden."
        )

    documentos = preparar_documentos_json(
        df_json_enriquecido
    )

    # ========================================================
    # PASO 6: GENERAR EXCEL TEMPORAL
    # ========================================================

    print("\n[6/8] Generando Excel enriquecido...")

    ruta_temporal = preparar_excel_enriquecido(
        df_excel_enriquecido
    )

    # ========================================================
    # PASO 7: PUBLICAR EN POSTGRESQL RENDER
    # ========================================================

    print("\n[7/8] Publicando JSONB en PostgreSQL Render...")

    try:

        # Se abre una transacción:
        # si falla la carga o validación, no se confirma.
        with conectar_bd() as conexion:

            crear_tabla(
                conexion
            )

            cantidad = cargar_documentos(
                conexion,
                documentos
            )

            validar_carga(
                conexion,
                documentos
            )

        # ====================================================
        # PASO 8: PUBLICAR EL EXCEL DEFINITIVO
        # ====================================================

        print("\n[8/8] Guardando Excel definitivo...")

        os.replace(
            ruta_temporal,
            RUTA_REPORTE_ENRIQUECIDO
        )

    finally:

        # Eliminar el temporal si hubo algún error.
        ruta_temporal.unlink(
            missing_ok=True
        )

    # ========================================================
    # RESULTADOS FINALES
    # ========================================================

    print("\n" + "=" * 60)
    print("PIPELINE 07 COMPLETADO CORRECTAMENTE")
    print("=" * 60)

    print(
        "Artículos originales: "
        f"{estadisticas_excel['articulos_base']:,}"
    )

    print(
        "Artículos con información comercial: "
        f"{estadisticas_excel['articulos_con_comercial']:,}"
    )

    print(
        "Artículos sin información comercial: "
        f"{estadisticas_excel['articulos_sin_comercial']:,}"
    )

    print(
        "Columnas originales: "
        f"{len(df_base_excel.columns)}"
    )

    print(
        "Columnas comerciales agregadas: "
        f"{len(COLUMNAS_COMERCIALES)}"
    )

    print(
        "Columnas totales del Excel: "
        f"{len(df_excel_enriquecido.columns)}"
    )

    print(
        "Documentos publicados en Render: "
        f"{cantidad:,}"
    )

    print(
        "Excel enriquecido: "
        f"{RUTA_REPORTE_ENRIQUECIDO}"
    )

    print("=" * 60)

    return cantidad
