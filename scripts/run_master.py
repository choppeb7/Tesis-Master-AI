"""Actualiza el informe de Compras y, opcionalmente, publica en Render."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.run_06_reporte_compras import RUTA_REPORTE

DIRECTORIO_PANEL = RUTA_REPORTE.parent / "06_dashboard_compras"
RUTA_P06 = DIRECTORIO_PANEL / RUTA_REPORTE.name
RUTA_ESTADO = DIRECTORIO_PANEL / "estado.json" #Indicar si está ejecutándose, completado o falló
RUTA_LOG = DIRECTORIO_PANEL / "ejecucion.log" #Guardar mensajes y errores de los scripts
RUTA_BLOQUEO = DIRECTORIO_PANEL / "ejecucion.lock" #mpedir dos ejecuciones simultáneas
PASO_REPORTE = "run_06_reporte_compras.py"
PASO_RENDER = "run_07_publicar_compras.py"
PASOS = (
    "run_01_data_preparation.py",
    "run_02_forecast_filter.py",
    "run_03_forecast_eda.py",
    "run_04_forecast_clustering.py",
    "run_05_forecast_inferencia.py",
    PASO_REPORTE,
    PASO_RENDER,
)


def guardar_estado(estado, mensaje):
    datos = {
        "estado": estado,
        "mensaje": mensaje,
        "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    temporal = RUTA_ESTADO.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")#sobre escribir el archivo temporal con los datos del estado
    temporal.replace(RUTA_ESTADO)#reemplazar el archivo de estado con el temporal para evitar corrupciones si se interrumpe la escritura


def publicar_reporte():
    with TemporaryDirectory(dir=DIRECTORIO_PANEL) as directorio:
        temporal = Path(directorio) / RUTA_P06.name
        shutil.copy2(RUTA_REPORTE, temporal)
        temporal.replace(RUTA_P06)


def main(*, incluir_render=True):

    pasos = PASOS if incluir_render else PASOS[:-1]
    DIRECTORIO_PANEL.mkdir(parents=True, exist_ok=True)
    #Evaluando si ya hay una ejecución en curso. Si es así, no se ejecuta de nuevo.
    try:
        bloqueo = RUTA_BLOQUEO.open("x", encoding="utf-8") #crea el archivo de bloqueo si no existe, sino lanza FileExistsError
    except FileExistsError:
        print("Ya hay una ejecución del maestro en curso.", flush=True) 
        return 1

    paso = "inicio"
    try:
        with bloqueo:
            bloqueo.write(str(os.getpid())) #devuelve el PID del proceso actual al archivo de bloqueo
        if not RUTA_P06.is_file() and RUTA_REPORTE.is_file(): #copiar el reporte final del pipeline 06 al directorio del panel si no existe
            publicar_reporte()

        entorno = {**os.environ, "PYTHONIOENCODING": "utf-8"} #creando un diccionario con las variables de entorno, heredamos las variables del sistema y agregamos PYTHONIOENCODING para que los scripts hijos usen UTF-8
        
        # 2. Abrir el archivo donde registraremos la ejecución.
        with RUTA_LOG.open("w", encoding="utf-8") as log: 
            # 3. Recorrer los scripts en orden.
            for numero, paso in enumerate(pasos, start=1):
           # Informar qué script estamos ejecutando.
                mensaje = f"Paso {numero}/{len(pasos)} · {paso}"

                guardar_estado("en ejecución", mensaje)

                print(mensaje, flush=True)
                print(mensaje, file=log, flush=True)

                # 4. Definir el script que vamos a ejecutar.
                ruta_script = PROJECT_ROOT / "scripts" / paso

                # 5. Ejecutarlo utilizando el mismo Python del maestro.
                subprocess.run(
                    [sys.executable #ruta del interprete python por ejemplo:C:\Users\CHOPPE\anaconda3\envs\tesis_ai\python.exe
                     , "-u", 
                     str(ruta_script)], #equivalente a ejecutar: C:\Users\CHOPPE\anaconda3\envs\tesis_ai\python.exe -u scripts\run_05_forecast_inferencia.py- 
                     #- entorno: variables de configuración que reciben los procesos.
                     # - sys.executable: intérprete que ejecuta el código y determina qué paquetes Python están disponibles.


                    cwd=PROJECT_ROOT,
                    env=entorno,
                    stdout=log, #Es el canal por el que Python envía normalmente los mensajes generados con print()
                    stderr=subprocess.STDOUT,#stderr es la salida estándar de errores. Con esta instrucción le decimos que los errores también se escriban en el mismo destino configurado para stdout.
                    check=True,# Si un pipeline devuelve un código de error, generar una excepción y detener la secuencia.
                )
                if paso == PASO_REPORTE:
                    publicar_reporte()
                print(f"Paso completado {numero}/{len(pasos)}", flush=True)

        # Informar a Streamlit que la ejecución fue exitosa.
        mensaje = "Se publicó el informe de Compras."
        if incluir_render:
            mensaje += " Se actualizó Render."
        guardar_estado("completo", mensaje)

        # Devolver código 0: ejecución exitosa.
        return 0

       
    
    # ESCENARIO 2: OCURRIÓ UN ERROR DURANTE LA EJECUCIÓN
    except (OSError, subprocess.CalledProcessError) as error:

        # Identificar el paso donde ocurrió el error.
        if paso == PASO_RENDER:
            mensaje = "El informe de Compras está actualizado. Falló el paso de publicación en Render."
        else:
            mensaje = f"Falló {paso}."
        mensaje += " Revisa el registro del maestro."

        # Informar a Streamlit sobre el fallo.
        guardar_estado("error", mensaje)

        # Mostrar los detalles del error en stderr.
        print(f"{mensaje}\n{error}", file=sys.stderr, flush=True)

        # Devolver código 1: ejecución fallida.
        return 1

    # ============================================================
    # LIMPIEZA: SE EJECUTA TANTO SI HAY ÉXITO COMO SI HAY ERROR
    # ============================================================

    finally:

        # Eliminar el bloqueo para permitir futuras ejecuciones.
        RUTA_BLOQUEO.unlink(missing_ok=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sin-render", action="store_true", help="Ejecutar hasta el informe de Compras.")
    argumentos = parser.parse_args()
    sys.exit(main(incluir_render=not argumentos.sin_render))
