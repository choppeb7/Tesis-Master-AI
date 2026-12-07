
import pandas as pd
import numpy as np


           


# =========================================================================================
# Filtrar dataframe por codigo de articulo para entrenar con dataframe y modelo definido
# =====================================================================================
def crear_df_por_articulo_modelo(df, codigo_articulo, modelo):
    """
    Crea un DataFrame filtrado por código de artículo y modelo.
    """
    df_filtrado = df[
        (df["unique_id"] == codigo_articulo) &
        (df["modelo"] == modelo)
    ].copy()
    
    return df_filtrado


from sklearn.metrics import mean_squared_error, mean_absolute_error, r2_score


# =========================================================================================
# Calculando metricas en articulo y modelo correspondiente a la iteracion 

# =====================================================================================
def calcular_metricas(df_articulo_modelo_filtrado):
    """
    Evalúa métricas de error para un DataFrame filtrado por artículo y modelo.
    """
    # Asegurar formato numérico
    df=df_articulo_modelo_filtrado.copy()
    df["y"] = pd.to_numeric(df["y"], errors="coerce").fillna(0)
    df["y_pred"] = pd.to_numeric(df["y_pred"], errors="coerce").fillna(0)
    # =====================================================
    # MÉTRICAS DEL HORIZONTE DE APROVISIONAMIENTO
    # =====================================================
    
    # 1. Calcular la demanda real acumulada.
    venta_real_total = df["y"].sum()
    
    # 2. Calcular la demanda pronosticada acumulada.
    prediccion_total = df["y_pred"].sum()

    # 3. Calcular el sesgo acumulado.
    # Positivo: subpronóstico.
    # Negativo: sobrepronóstico.
    bias_total_periodo_evaluacion = (
        venta_real_total - prediccion_total
    )

    # 4. Calcular la magnitud del sesgo acumulado.
    bias_absoluto = abs(bias_total_periodo_evaluacion)

    # 5. Clasificar la dirección del sesgo.
    if bias_total_periodo_evaluacion < 0:
        sesgo = "Sobrepronóstico"
    elif bias_total_periodo_evaluacion > 0:
        sesgo = "Subpronóstico"
    else:
        sesgo = "Exacto"

    # 5. Calcular el error porcentual del horizonte.
    if venta_real_total > 0:
        error_horizonte_pct = (
            100 * bias_absoluto / venta_real_total
        )
    else:
        error_horizonte_pct = np.nan

    # =====================================================
    # MÉTRICAS DEL PRONÓSTICO MENSUAL
    # =====================================================

    # 6. Calcular los errores de cada mes.
    error = df["y"] - df["y_pred"]

    # 7. Calcular errores absolutos.
    error_absoluto = error.abs()
    
    # 8. Sumar todos los errores absolutos.
    error_absoluto_total = error_absoluto.sum()

    # 9. Calcular MAE.
    mae = error_absoluto.mean()

    # 10. Calcular MSE y RMSE.
    mse = mean_squared_error(df["y"], df["y_pred"])
    rmse = np.sqrt(mse)

    # 11. Calcular WAPE mensual.
    if venta_real_total > 0:
        wape = 100 * error_absoluto_total / venta_real_total
    else:
        wape = np.nan

    # 12. Calcular MAPE solamente en meses con demanda.
    meses_con_demanda = df["y"] > 0

    if meses_con_demanda.any():
        mape = (
            100 * (
                error_absoluto[meses_con_demanda]
                / df.loc[meses_con_demanda, "y"]
            ).mean()
        )
    else:
        mape = np.nan

     # =====================================================
    # WAPE PARA RANKING
    # =====================================================

    # 21. Definir el comportamiento cuando no hubo demanda.
    if venta_real_total == 0 and np.isclose(prediccion_total, 0):

        wape_ranking = 0
        caso_demanda_test = "Sin demanda y predicción cero"

    elif venta_real_total == 0 and prediccion_total > 0:

        wape_ranking = np.inf
        caso_demanda_test = "Sin demanda y con sobrepronóstico"

    else:

        wape_ranking = wape
        caso_demanda_test = "Con demanda real"


    # =====================================================
    # CONSOLIDACIÓN DE RESULTADOS
    # =====================================================
  


    Serie_filtrada_con_metricas = pd.Series({
         # 1. Identificación
        "unique_id": df["unique_id"].iloc[0],
        "modelo": df["modelo"].iloc[0],
        
        # Demanda acumulada del horizonte
        "y_real": round(venta_real_total, 2),
        "y_pred": round(prediccion_total, 2),

        # 3. Métricas principales: aprovisionamiento
        "error_horizonte_pct": round(error_horizonte_pct, 2),
        "bias_total_abs_periodo_evaluacion":round(abs(bias_total_periodo_evaluacion), 2),
        "sesgo": sesgo,

         # 4. Precisión del pronóstico mensual
        "WAPE": float(f"{wape:.2f}"),
        "error_absoluto_total": round(error_absoluto_total, 2),
        "MAE": round(mae, 2),

        # 5. Penalización de errores extremos
        "RMSE": round(rmse, 2),
        "MSE": round(mse, 2),


        # 6. Métricas complementarias
        "MAPE": round(mape, 2),

        # 7. Selección especial con demanda cero
        "WAPE_ranking": float(f"{wape_ranking:.2f}"),
        "caso_demanda_test": caso_demanda_test


    })
    if "segmento_cluster" in df.columns:
        Serie_filtrada_con_metricas["segmento_cluster"] = df["segmento_cluster"].iloc[0]

    df_metricas_articulo_modelo= Serie_filtrada_con_metricas.to_frame().T
    return df_metricas_articulo_modelo


#=========================================================================================
# Funcion principal del calculo de metricas
# =====================================================================================
def evaluando_metricas_por_articulo_modelo(df):
    lista_resultados=[]
    articulos=df["unique_id"].dropna().unique().tolist()
    modelos=df["modelo"].dropna().unique().tolist()
  

    for articulo in articulos:
        for modelo in modelos:
            df_filtrado = crear_df_por_articulo_modelo(df, articulo, modelo)
            df_metricas_articulo_modelo=calcular_metricas(df_filtrado)
            lista_resultados.append(df_metricas_articulo_modelo)

    df_metricas = pd.concat(
    lista_resultados,
    axis=0,
    ignore_index=True
) 
    return df_metricas
           
