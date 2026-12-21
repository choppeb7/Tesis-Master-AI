from statsforecast.models import CrostonClassic, CrostonOptimized, CrostonSBA, IMAPA, TSB

from .forecast_config import NOMBRE_MODELO_DUMMY, VENTANA_DUMMY

# ===============================================================
# Funcion clave funcion Listado de modelos Statsforecast a evaluar
# ===============================================================

def obtener_modelos_statsforecast():
    return {
        "CrostonClassic": CrostonClassic(),
        "CrostonOptimized": CrostonOptimized(),
        "CrostonSBA": CrostonSBA(),
        "IMAPA": IMAPA(),
        "TSB": TSB(alpha_d=0.1, alpha_p=0.1)
    }


# ===============================================================
# Funcion clave funcion Listado de modelos Statsforecast a evaluar
# ===============================================================

def calcular_dummy_promedio(df_train, ventana=VENTANA_DUMMY):
    """Promedia las últimas observaciones disponibles del histórico recibido."""
    df_promedio = (
        df_train
        .sort_values(["unique_id", "ds"])
        .groupby("unique_id", group_keys=False)
        .tail(ventana)
        .groupby("unique_id", as_index=False)
        .agg(**{NOMBRE_MODELO_DUMMY: ("y", "mean")})
    )

    return df_promedio
