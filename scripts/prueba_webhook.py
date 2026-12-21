
"""
============================================================
REABASTINAITOR - PRUEBA DE CONEXIÓN WEBHOOK N8N

INPUT:
    Credenciales guardadas en .streamlit/secrets.toml

PROCESS:
    1. Leer URL y token del Webhook.
    2. Generar un identificador de sesión.
    3. Enviar pregunta mediante HTTP POST.
    4. Validar respuesta del servidor.
    5. Mostrar respuesta del asistente.

OUTPUT:
    Resultado de la conexión y respuesta del LLM.
============================================================
"""

from pathlib import Path
import tomllib
import uuid

import requests


# ============================================================
# 1. RUTAS DEL PROYECTO
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RUTA_SECRETS = (
    PROJECT_ROOT
    / "streamlit_app"
    / ".streamlit"
    / "secrets.toml"
)
print (f"Ruta del archivo de credenciales: {RUTA_SECRETS}")

# ============================================================
# 2. LEER CONFIGURACIÓN
# ============================================================

def cargar_configuracion():

    if not RUTA_SECRETS.exists():
        raise FileNotFoundError(
            f"No se encontró el archivo: {RUTA_SECRETS}"
        )

    with open(RUTA_SECRETS, "rb") as archivo:
        configuracion = tomllib.load(archivo)

    webhook_url = configuracion["N8N_WEBHOOK_URL"]
    webhook_token = configuracion["N8N_WEBHOOK_TOKEN"]

    return webhook_url, webhook_token


# ============================================================
# 3. ENVIAR PREGUNTA A N8N
# ============================================================

def consultar_webhook(pregunta, session_id):

    webhook_url, webhook_token = cargar_configuracion()

    payload = {
        "pregunta": pregunta,
        "session_id": session_id
    }

    headers = {
        "Content-Type": "application/json",
        "X-ReabastinAitor-Key": webhook_token
    }

    response = requests.post(
        url=webhook_url,
        json=payload,
        headers=headers,
        timeout=(10, 120)
    )

    print(f"HTTP STATUS: {response.status_code}")

    response.raise_for_status()

    return response.json()


# ============================================================
# 4. PRUEBA PRINCIPAL
# ============================================================

def main():

    print("=" * 60)
    print("PRUEBA WEBHOOK - REABASTINAITOR")
    print("=" * 60)

    session_id = str(uuid.uuid4())

    pregunta = (
        "¿Cual es el stock minimo para el ariculo Q280?"
    )

    print(f"\nPregunta: {pregunta}")
    print(f"Session ID: {session_id}")

    resultado = consultar_webhook(
        pregunta=pregunta,
        session_id=session_id
    )

    respuesta = resultado.get("respuesta")

    if not isinstance(respuesta, str):
        raise ValueError(
            "El Webhook no devolvió el campo 'respuesta'."
        )

    print("\nRESPUESTA DEL ASISTENTE:")
    print("-" * 60)
    print(respuesta)
    print("-" * 60)


# ============================================================
# 5. EJECUCIÓN
# ============================================================

if __name__ == "__main__":
    main()
