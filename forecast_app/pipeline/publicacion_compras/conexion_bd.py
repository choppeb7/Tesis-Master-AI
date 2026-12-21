
"""Pipeline 07: conexión a PostgreSQL en Render."""

"""Pipeline 07: conexión a PostgreSQL en Render."""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv


# ============================================================
# 1. CONFIGURACIÓN
# ============================================================

# Identificar la raíz del proyecto.
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Ubicación del archivo con las credenciales.
RUTA_ENV = PROJECT_ROOT / ".env"


# ============================================================
# 2. ESTABLECER CONEXIÓN CON POSTGRESQL
#
# INPUT:
#   Variables PGHOST, PGPORT, PGDATABASE, PGUSER,
#   PGPASSWORD y PGSSLMODE.
#
# PROCESS:
#   Cargar las credenciales y establecer la conexión.
#
# OUTPUT:
#   conexion: conexión activa con PostgreSQL.
# ============================================================

def conectar_bd():

    # Cargar las variables del archivo .env.
    load_dotenv(RUTA_ENV)

    # Validar que las variables necesarias estén definidas.
    variables = [
        "PGHOST",
        "PGPORT",
        "PGDATABASE",
        "PGUSER",
        "PGPASSWORD",
        "PGSSLMODE",
    ]

    faltantes = [
        variable
        for variable in variables
        if not os.getenv(variable)
    ]

    if faltantes:
        raise ValueError(
            "Faltan variables de conexión: "
            + ", ".join(faltantes)
        )

    # Psycopg utiliza automáticamente las variables PG*
    # del entorno para establecer la conexión.
    conexion = psycopg.connect(
        connect_timeout=15
    )

    return conexion


# ============================================================
# 3. PRUEBA INDEPENDIENTE DE CONEXIÓN
# ============================================================

if __name__ == "__main__":

    with conectar_bd() as conexion:

        resultado = conexion.execute("SELECT 1").fetchone()

        if resultado[0] == 1:
            print("Conexión exitosa con PostgreSQL en Render.")