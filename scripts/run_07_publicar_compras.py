
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from forecast_app.pipeline.data_preparation.connections import crear_engine_sqlserver
from forecast_app.pipeline.publicacion_compras.main_pipeline import main


if __name__ == "__main__":
    motor_sql_server = crear_engine_sqlserver()
    try:
        main(motor_sql_server)
    finally:
        motor_sql_server.dispose()
