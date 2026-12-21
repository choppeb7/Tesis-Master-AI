
"""Pipeline 07: extracción de información comercial desde SAP Business One."""

from pathlib import Path

import pandas as pd
from sqlalchemy import text


# ============================================================
# 1. CONFIGURACIÓN
# ============================================================

# Ubicación de la consulta SQL de vendedores y clientes.
RUTA_SQL = (
    Path(__file__).resolve().parent
    / "sql"
    / "consulta_vendedores_clientes_24m.sql"
)

# Columnas esperadas del resultado SQL.
COLUMNAS_ESPERADAS = [
    "codigo_articulo",
    "codigo_cliente",
    "nombre_cliente",
    "slpcode_origen",
    "vendedor",
    "email_vendedor",
    "unidades_netas_24m",
    "venta_neta_usd_24m",
    "ultima_compra_cliente",
]


# ============================================================
# 2. CONSULTAR INFORMACIÓN COMERCIAL
#
# INPUT:
#   conexion_sql_server: conexión SQLAlchemy activa a SAP.
#
# PROCESS:
#   Leer la consulta SQL, ejecutarla y validar su resultado.
#
# OUTPUT:
#   df_ventas: DataFrame con una fila por artículo y cliente.
# ============================================================

def consultar_ventas_clientes(conexion_sql_server):

    # 1. Validar que el archivo SQL exista.
    if not RUTA_SQL.is_file():
        raise FileNotFoundError(
            f"No se encontró la consulta SQL: {RUTA_SQL}"
        )

    # 2. Leer la consulta almacenada en el archivo.
    consulta = RUTA_SQL.read_text(encoding="utf-8")

    # 3. Ejecutar la consulta en SQL Server.
    df_ventas = pd.read_sql_query(
        sql=text(consulta),
        con=conexion_sql_server
    )

    # 4. Validar que SQL devolvió las columnas esperadas.
    faltantes = [
        columna
        for columna in COLUMNAS_ESPERADAS
        if columna not in df_ventas.columns
    ]

    if faltantes:
        raise ValueError(
            "Faltan columnas en la consulta comercial: "
            + ", ".join(faltantes)
        )

    # 5. Normalizar los códigos para el posterior merge.
    df_ventas["codigo_articulo"] = (
        df_ventas["codigo_articulo"]
        .astype("string")
        .str.strip()
    )

    df_ventas["codigo_cliente"] = (
        df_ventas["codigo_cliente"]
        .astype("string")
        .str.strip()
    )

    # 6. Validar identificadores.
    if (
        df_ventas["codigo_articulo"].isna().any()
        or df_ventas["codigo_articulo"].eq("").any()
        or df_ventas["codigo_cliente"].isna().any()
        or df_ventas["codigo_cliente"].eq("").any()
    ):
        raise ValueError(
            "La consulta comercial devolvió códigos vacíos."
        )

    # 7. Validar que exista como máximo una fila por
    #    combinación de artículo y cliente.
    duplicados = df_ventas.duplicated(
        subset=["codigo_articulo", "codigo_cliente"]
    )

    if duplicados.any():
        raise ValueError(
            "La consulta comercial devolvió combinaciones "
            "duplicadas de artículo y cliente."
        )

    # 8. Informar el resultado de la extracción.
    print(
        f"Consulta comercial completada: "
        f"{len(df_ventas):,} combinaciones artículo-cliente."
    )

    return df_ventas
