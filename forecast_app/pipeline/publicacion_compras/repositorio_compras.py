
"""Pipeline 07: creación de tabla y publicación de Compras en PostgreSQL."""

from datetime import datetime, timezone

from psycopg.types.json import Jsonb


# ============================================================
# 1. CREAR TABLA SI NO EXISTE
#
# INPUT:
#   conexion: conexión activa con PostgreSQL.
#
# PROCESS:
#   Crear la tabla con código, JSONB y fecha de carga.
#
# OUTPUT:
#   Tabla compras_articulos disponible.
# ============================================================

def crear_tabla(conexion):

    consulta = """
        CREATE TABLE IF NOT EXISTS compras_articulos (
            codigo_articulo TEXT PRIMARY KEY,
            datos JSONB NOT NULL,
            fecha_carga TIMESTAMPTZ NOT NULL
        )
    """

    conexion.execute(consulta)


# ============================================================
# 2. REEMPLAZAR LOS ARTÍCULOS EN POSTGRESQL
#
# INPUT:
#   conexion: conexión activa con PostgreSQL.
#   documentos: lista de diccionarios del Pipeline 07.
#
# PROCESS:
#   Validar documentos, eliminar la carga anterior e insertar
#   todos los artículos actuales con una misma fecha.
#
# OUTPUT:
#   Cantidad de artículos insertados.
# ============================================================

def cargar_documentos(conexion, documentos):

    # Validar que existan artículos para publicar.
    if not documentos:
        raise ValueError("No se permite publicar una carga vacía.")

    # Identificar los códigos de todos los artículos.
    codigos = [
        documento["codigo_articulo"]
        for documento in documentos
    ]

    # Validar códigos vacíos o duplicados.
    if any(not isinstance(codigo, str) or not codigo.strip()
           for codigo in codigos):
        raise ValueError("Existen códigos de artículo vacíos.")

    if len(codigos) != len(set(codigos)):
        raise ValueError("Existen códigos de artículo duplicados.")

    # Definir una fecha de carga común para todos los artículos.
    fecha_carga = datetime.now(timezone.utc)

    # Preparar los parámetros para la inserción.
    parametros = [
        (
            documento["codigo_articulo"],
            Jsonb(documento),
            fecha_carga
        )
        for documento in documentos
    ]

    with conexion.cursor() as cursor:

        # Impedir que dos publicaciones modifiquen la tabla
        # simultáneamente. El bloqueo termina con la transacción.
        cursor.execute(
            "LOCK TABLE compras_articulos IN SHARE ROW EXCLUSIVE MODE"
        )

        # Eliminar todos los artículos de la carga anterior.
        cursor.execute(
            "DELETE FROM compras_articulos"
        )

        # Insertar los artículos de la nueva carga.
        cursor.executemany(
            """
            INSERT INTO compras_articulos (
                codigo_articulo,
                datos,
                fecha_carga
            )
            VALUES (%s, %s, %s)
            """,
            parametros
        )

    return len(documentos)


# ============================================================
# 3. VALIDAR LA PUBLICACIÓN
#
# INPUT:
#   conexion: conexión utilizada para la carga.
#   documentos: artículos que debían publicarse.
#
# PROCESS:
#   Verificar cantidad de registros, fecha uniforme y códigos.
#
# OUTPUT:
#   True si la validación es correcta; excepción si falla.
# ============================================================

def validar_carga(conexion, documentos):

    with conexion.cursor() as cursor:

        cursor.execute("""
            SELECT
                COUNT(*),
                COUNT(DISTINCT codigo_articulo),
                COUNT(DISTINCT fecha_carga)
            FROM compras_articulos
        """)

        total_bd, codigos_unicos, fechas_distintas = cursor.fetchone()

        cursor.execute(
            "SELECT codigo_articulo FROM compras_articulos"
        )

        codigos_bd = {
            fila[0]
            for fila in cursor.fetchall()
        }

    codigos_esperados = {
        documento["codigo_articulo"]
        for documento in documentos
    }

    if total_bd != len(documentos):
        raise ValueError(
            f"Cantidad incorrecta: esperados={len(documentos)}, "
            f"guardados={total_bd}."
        )

    if codigos_unicos != total_bd:
        raise ValueError("Se detectaron códigos duplicados.")

    if codigos_bd != codigos_esperados:
        raise ValueError(
            "Los códigos almacenados no coinciden con la carga."
        )

    if fechas_distintas != 1:
        raise ValueError(
            "Los artículos no tienen una fecha de carga uniforme."
        )

    return True
