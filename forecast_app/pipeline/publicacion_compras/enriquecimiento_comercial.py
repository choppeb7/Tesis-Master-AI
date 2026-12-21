
"""
PIPELINE 07 - ENRIQUECIMIENTO COMERCIAL

INPUT:
    df_ventas:
        DataFrame obtenido desde SAP Business One.

        Una fila por combinación artículo-cliente,
        con ventas netas de los últimos 24 meses.

PROCESS:
    1. Validar las columnas y datos comerciales.
    2. Calcular facturación neta real por artículo.
    3. Identificar clientes con facturación neta positiva.
    4. Clasificar artículos como Unicliente o Multicliente.
    5. Ordenar clientes por facturación neta USD.
    6. Seleccionar los tres clientes principales.
    7. Asociar cada cliente con su vendedor ACTUAL.
    8. Generar columnas comerciales planas y ordenadas.

OUTPUT:
    df_comercial:
        Una fila por artículo.

        26 columnas:
            codigo_articulo
            + 25 columnas comerciales.

    No se generan diccionarios anidados.
    No se exporta el historial completo de clientes.
    No se exportan vendedores fuera de los Top 3 clientes.

NOTA:
    La homologación SlpCode -> vendedor/email se realiza
    previamente en consulta_vendedores_clientes_24m.sql.
"""

import math

import pandas as pd


# ============================================================
# 1. CONFIGURACIÓN
# ============================================================

PERIODO_MESES = 24
TOP_CLIENTES = 3


COLUMNAS_OBLIGATORIAS = [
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
# 2. DEFINICIÓN DEL ORDEN DE COLUMNAS COMERCIALES
#
# Las columnas se agregarán al final del reporte de Compras
# cuando se realice el LEFT MERGE en main_pipeline.py.
# ============================================================

COLUMNAS_COMERCIALES = [
    "periodo_meses",
    "cantidad_clientes",
    "tipo_cliente",
    "venta_neta_total_usd_24m",
]

for posicion in range(1, TOP_CLIENTES + 1):

    COLUMNAS_COMERCIALES.extend([
        f"codigo_cliente_top_{posicion}",
        f"cliente_top_{posicion}",
        f"vendedor_top_{posicion}",
        f"email_vendedor_top_{posicion}",
        f"venta_neta_usd_top_{posicion}",
        f"unidades_vendidas_top_{posicion}",
        f"pct_participacion_top_{posicion}",
    ])


# ============================================================
# 3. ESTRUCTURA COMERCIAL VACÍA
#
# INPUT:
#   Ninguno.
#
# PROCESS:
#   Generar las 25 columnas comerciales con valores
#   predeterminados.
#
# OUTPUT:
#   Diccionario plano con las columnas comerciales.
#
# Esta función se utilizará también en main_pipeline.py
# para artículos del reporte que no tienen ventas en SAP.
# ============================================================

def informacion_comercial_vacia():

    resultado = {
        "periodo_meses": PERIODO_MESES,
        "cantidad_clientes": 0,
        "tipo_cliente": "Sin cliente neto positivo",
        "venta_neta_total_usd_24m": 0.0,
    }

    for posicion in range(1, TOP_CLIENTES + 1):

        resultado.update({
            f"codigo_cliente_top_{posicion}": None,
            f"cliente_top_{posicion}": None,
            f"vendedor_top_{posicion}": None,
            f"email_vendedor_top_{posicion}": None,
            f"venta_neta_usd_top_{posicion}": 0.0,
            f"unidades_vendidas_top_{posicion}": 0.0,
            f"pct_participacion_top_{posicion}": 0.0,
        })

    return resultado


# ============================================================
# 4. CONVERSIÓN SEGURA DE TEXTO
#
# INPUT:
#   Valor procedente de SQL Server o pandas.
#
# OUTPUT:
#   Texto compatible con JSON o None.
# ============================================================

def texto_o_none(valor):

    if pd.isna(valor):
        return None

    return str(valor)


# ============================================================
# 5. VALIDACIÓN Y PREPARACIÓN DE DATOS
#
# INPUT:
#   df_ventas:
#       Una fila por artículo-cliente.
#
# PROCESS:
#   Comprobar columnas, identificadores, duplicados
#   y valores numéricos.
#
# OUTPUT:
#   DataFrame comercial validado.
# ============================================================

def preparar_datos_comerciales(df_ventas):

    # --------------------------------------------------------
    # 5.1. Verificar columnas obligatorias.
    # --------------------------------------------------------

    faltantes = [
        columna
        for columna in COLUMNAS_OBLIGATORIAS
        if columna not in df_ventas.columns
    ]

    if faltantes:

        raise ValueError(
            "Faltan columnas en el DataFrame comercial: "
            + ", ".join(faltantes)
        )

    df = df_ventas.copy()

    # --------------------------------------------------------
    # 5.2. Normalizar códigos.
    # --------------------------------------------------------

    for columna in [
        "codigo_articulo",
        "codigo_cliente"
    ]:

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
                f"Se encontraron códigos inválidos en {columna}."
            )

    # --------------------------------------------------------
    # 5.3. Validar unicidad artículo-cliente.
    # --------------------------------------------------------

    duplicados = df.duplicated(
        subset=[
            "codigo_articulo",
            "codigo_cliente"
        ]
    )

    if duplicados.any():

        ejemplos = (
            df.loc[
                duplicados,
                ["codigo_articulo", "codigo_cliente"]
            ]
            .head(5)
            .to_dict(orient="records")
        )

        raise ValueError(
            "La consulta comercial devolvió combinaciones "
            f"artículo-cliente duplicadas: {ejemplos}"
        )

    # --------------------------------------------------------
    # 5.4. Convertir y validar importes y unidades.
    # --------------------------------------------------------

    for columna in [
        "unidades_netas_24m",
        "venta_neta_usd_24m"
    ]:

        df[columna] = pd.to_numeric(
            df[columna],
            errors="raise"
        )

        if df[columna].isna().any():

            raise ValueError(
                f"Existen valores nulos en {columna}."
            )

        if not df[columna].map(
            lambda valor: math.isfinite(float(valor))
        ).all():

            raise ValueError(
                f"Existen valores no finitos en {columna}."
            )

    return df


# ============================================================
# 6. CONSOLIDACIÓN COMERCIAL POR ARTÍCULO
#
# INPUT:
#   df_ventas:
#       Una fila por artículo y cliente.
#
# PROCESS:
#   - Calcular ventas netas del artículo.
#   - Identificar clientes con ventas positivas.
#   - Calcular ranking por facturación neta en USD.
#   - Seleccionar únicamente los tres principales.
#   - Incorporar vendedor actual, correo y unidades.
#
# OUTPUT:
#   df_comercial:
#       Una fila por artículo.
#       26 columnas planas y ordenadas.
# ============================================================

def resumir_informacion_comercial(df_ventas):

    # ========================================================
    # PASO 1: PREPARAR DATOS
    # ========================================================

    df = preparar_datos_comerciales(df_ventas)

    registros = []

    # ========================================================
    # PASO 2: AGRUPAR POR ARTÍCULO
    # ========================================================

    for codigo, grupo in df.groupby(
        "codigo_articulo",
        sort=True
    ):

        comercial = informacion_comercial_vacia()

        # ----------------------------------------------------
        # 2.1. Facturación neta real del artículo.
        #
        # Incluye notas de crédito, valores negativos
        # y cualquier devolución neta registrada.
        # ----------------------------------------------------

        venta_neta_total = grupo[
            "venta_neta_usd_24m"
        ].sum()

        comercial["venta_neta_total_usd_24m"] = float(
            venta_neta_total
        )

        # ====================================================
        # PASO 3: CLIENTES CON FACTURACIÓN NETA POSITIVA
        # ====================================================

        clientes_positivos = grupo.loc[
            grupo["venta_neta_usd_24m"] > 0
        ].copy()

        cantidad_clientes = (
            clientes_positivos["codigo_cliente"].nunique()
        )

        comercial["cantidad_clientes"] = int(
            cantidad_clientes
        )

        # ----------------------------------------------------
        # 3.1. Clasificar el artículo.
        # ----------------------------------------------------

        if cantidad_clientes == 0:

            comercial["tipo_cliente"] = (
                "Sin cliente neto positivo"
            )

        elif cantidad_clientes == 1:

            comercial["tipo_cliente"] = "Unicliente"

        else:

            comercial["tipo_cliente"] = "Multicliente"

        # ====================================================
        # PASO 4: BASE DE PARTICIPACIÓN COMERCIAL
        # ====================================================

        # Denominador: facturación neta positiva de TODOS
        # los clientes del artículo.
        #
        # Los clientes negativos no participan en el ranking,
        # pero sí en la facturación neta total del artículo.

        total_participacion = (
            clientes_positivos["venta_neta_usd_24m"].sum()
        )

        # ====================================================
        # PASO 5: RANKING POR FACTURACIÓN NETA USD
        # ====================================================

        # El ranking NO depende de unidades vendidas.
        # codigo_cliente únicamente desempata importes iguales.

        clientes_positivos = clientes_positivos.sort_values(
            by=[
                "venta_neta_usd_24m",
                "codigo_cliente"
            ],
            ascending=[
                False,
                True
            ]
        )

        top_3 = clientes_positivos.head(
            TOP_CLIENTES
        )

        # ====================================================
        # PASO 6: ASIGNAR COLUMNAS TOP 1, TOP 2 Y TOP 3
        # ====================================================

        for posicion, fila in enumerate(
            top_3.itertuples(index=False),
            start=1
        ):

            # ------------------------------------------------
            # 6.1. Participación del cliente.
            # ------------------------------------------------

            participacion = (
                float(
                    fila.venta_neta_usd_24m
                    / total_participacion
                    * 100
                )
                if total_participacion > 0
                else 0.0
            )

            # ------------------------------------------------
            # 6.2. Datos del cliente y vendedor actual.
            # ------------------------------------------------

            comercial.update({

                f"codigo_cliente_top_{posicion}": str(
                    fila.codigo_cliente
                ),

                f"cliente_top_{posicion}": texto_o_none(
                    fila.nombre_cliente
                ),

                f"vendedor_top_{posicion}": texto_o_none(
                    fila.vendedor
                ),

                f"email_vendedor_top_{posicion}": texto_o_none(
                    fila.email_vendedor
                ),

                f"venta_neta_usd_top_{posicion}": float(
                    fila.venta_neta_usd_24m
                ),

                f"unidades_vendidas_top_{posicion}": float(
                    fila.unidades_netas_24m
                ),

                f"pct_participacion_top_{posicion}": round(
                    participacion,
                    2
                ),

            })

        # ====================================================
        # PASO 7: REGISTRO PLANO POR ARTÍCULO
        # ====================================================

        registros.append({

            "codigo_articulo": str(codigo),

            **comercial

        })

    # ========================================================
    # PASO 8: CONSTRUIR EL DATAFRAME COMERCIAL
    # ========================================================

    columnas_finales = [
        "codigo_articulo",
        *COLUMNAS_COMERCIALES
    ]

    df_comercial = pd.DataFrame(
        registros,
        columns=columnas_finales
    )

    # --------------------------------------------------------
    # 8.1. Validar unicidad.
    # --------------------------------------------------------

    if df_comercial[
        "codigo_articulo"
    ].duplicated().any():

        raise ValueError(
            "El enriquecimiento comercial generó "
            "artículos duplicados."
        )

    # --------------------------------------------------------
    # 8.2. Validar estructura final.
    # --------------------------------------------------------

    if list(df_comercial.columns) != columnas_finales:

        raise ValueError(
            "Las columnas comerciales no coinciden "
            "con el esquema esperado."
        )

    print(
        "Enriquecimiento comercial completado: "
        f"{len(df_comercial):,} artículos, "
        f"{len(df_comercial.columns)} columnas."
    )

    return df_comercial
