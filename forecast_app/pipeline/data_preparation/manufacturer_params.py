from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd


RUTA_FABRICANTES = Path(__file__).resolve().parents[2] / "data" / "input" / "fabricantes_repuestos_cerosa.xlsx"
COLUMNA_PLAZO_FABRICANTE = "lead_time_promedio_fabricante [dias]"
COLUMNA_COBERTURA = "meses_objetivo_cobertura"
MAX_MESES_COBERTURA = 8
COLUMNAS_FABRICANTES_REQUERIDAS = [
    "codigo_fabricante",
    "marca_fabricante",
    "fabricante_stock",
    "meses_objetivo_cobertura"
]


def mascara_meses_cobertura(coberturas, cantidad_meses):
    """Marca los meses pronosticados que cubre cada artículo."""
    meses = pd.to_numeric(coberturas, errors="coerce")
    maximo = min(cantidad_meses, MAX_MESES_COBERTURA)
    invalidos = meses.isna() | ~meses.between(0, maximo) | meses.mod(1).ne(0)
    if invalidos.any():
        raise ValueError(f"{COLUMNA_COBERTURA} debe ser un entero entre 0 y {maximo}.")
    return np.arange(1, cantidad_meses + 1) <= meses.to_numpy(dtype=int)[:, None]


def interpretar_fabricante_stock(valores):
    return valores.astype("string").str.strip().str.casefold().map({
        "true": True, "1": True, "1.0": True,
        "false": False, "0": False, "0.0": False,
    })


def validar_excel_fabricantes(contenido):
    """Revisar la primera hoja y devolver los datos y los errores de parametrización."""
    archivo = BytesIO(contenido)
    encabezado = pd.read_excel(archivo, header=None, nrows=1)
    if encabezado.empty:
        return pd.DataFrame(), ["La primera hoja está vacía."]
    columnas = encabezado.iloc[0].dropna()
    faltantes = {
        *COLUMNAS_FABRICANTES_REQUERIDAS, "cantidad_articulos", COLUMNA_PLAZO_FABRICANTE,
    } - set(columnas)
    errores = []
    if faltantes:
        errores.append(f"Faltan columnas requeridas: {', '.join(sorted(faltantes))}.")
    if columnas.duplicated().any():
        errores.append("Hay encabezados duplicados en la primera hoja.")
    if errores:
        return pd.DataFrame(), errores

    archivo.seek(0)
    datos = pd.read_excel(archivo)
    if datos.empty:
        return datos, ["La primera hoja no contiene fabricantes."]

    def registrar(mascara, mensaje):
        if mascara.any():
            filas = ", ".join(str(i + 2) for i in datos.index[mascara][:5])
            errores.append(f"{mensaje} ({int(mascara.sum())} filas; ejemplos: {filas}).")

    marcas = datos["marca_fabricante"].astype("string").str.strip().str.casefold()
    codigos = pd.to_numeric(datos["codigo_fabricante"], errors="coerce")
    activos = interpretar_fabricante_stock(datos["fabricante_stock"])
    activos_validos = activos.eq(True).fillna(False)
    registrar(marcas.fillna("").eq(""), "Hay marcas vacías")
    registrar(marcas.notna() & marcas.duplicated(keep=False), "Hay marcas duplicadas")
    registrar(
        ~np.isfinite(codigos) | codigos.mod(1).ne(0) | codigos.lt(-1)
        | (codigos.eq(-1) & activos_validos),
        "El código debe ser un entero no negativo; -1 se admite solo para registros inactivos",
    )
    registrar(codigos.notna() & codigos.duplicated(keep=False), "Hay códigos duplicados")
    registrar(activos.isna(), "fabricante_stock debe ser TRUE/FALSE o 1/0")
    if not activos_validos.any():
        errores.append("Debe existir al menos un fabricante activo.")

    cantidades = pd.to_numeric(datos["cantidad_articulos"], errors="coerce")
    registrar(
        ~np.isfinite(cantidades) | cantidades.lt(0) | cantidades.mod(1).ne(0),
        "cantidad_articulos debe ser un entero no negativo",
    )
    cobertura = pd.to_numeric(datos[COLUMNA_COBERTURA], errors="coerce")
    registrar(
        (activos_validos | datos[COLUMNA_COBERTURA].notna())
        & (~cobertura.between(0, MAX_MESES_COBERTURA) | cobertura.mod(1).ne(0)),
        f"{COLUMNA_COBERTURA} debe ser un entero entre 0 y {MAX_MESES_COBERTURA}",
    )
    plazo = pd.to_numeric(datos[COLUMNA_PLAZO_FABRICANTE], errors="coerce")
    registrar(
        (activos_validos | datos[COLUMNA_PLAZO_FABRICANTE].notna()) & (~np.isfinite(plazo) | plazo.lt(0)),
        f"{COLUMNA_PLAZO_FABRICANTE} debe ser numérico, finito y no negativo cuando se informa o el fabricante está activo",
    )
    datos["fabricante_stock"] = activos
    return datos, errores


def cargar_fabricantes_parametrizados(ruta_fabricantes):
    """
    Carga el archivo Excel de fabricantes parametrizados.

    El archivo debe contener como mínimo:
    - codigo_fabricante
    - marca_fabricante
    - fabricante_stock
    - meses_objetivo_cobertura

    Este archivo permite definir qué fabricantes se consideran de stock
    y cuántos meses de cobertura objetivo se desea manejar por marca.
    """

    ruta_fabricantes = Path(ruta_fabricantes)

    if not ruta_fabricantes.exists():
        raise FileNotFoundError(
            f"No se encontró el archivo de fabricantes: {ruta_fabricantes}"
        )

    df_fabricantes = pd.read_excel(ruta_fabricantes)

    columnas_faltantes = [
        columna
        for columna in COLUMNAS_FABRICANTES_REQUERIDAS
        if columna not in df_fabricantes.columns
    ]

    if columnas_faltantes:
        raise ValueError(
            "Faltan columnas requeridas en el archivo de fabricantes: "
            + ", ".join(columnas_faltantes)
        )

    df_fabricantes = df_fabricantes.copy()

    df_fabricantes["marca_fabricante"] = (
        df_fabricantes["marca_fabricante"]
        .astype(str)
        .str.strip()
    )

    df_fabricantes["codigo_fabricante"] = pd.to_numeric(
        df_fabricantes["codigo_fabricante"],
        errors="coerce"
    )

    fabricante_stock = interpretar_fabricante_stock(df_fabricantes["fabricante_stock"])
    if fabricante_stock.isna().any():
        raise ValueError("fabricante_stock debe contener TRUE/FALSE o 1/0.")
    df_fabricantes["fabricante_stock"] = fabricante_stock.astype(bool)

    df_fabricantes["meses_objetivo_cobertura"] = pd.to_numeric(
        df_fabricantes["meses_objetivo_cobertura"],
        errors="coerce"
    )

    return df_fabricantes


def obtener_fabricantes_considerados(df_fabricantes):
    """
    Obtiene la lista de fabricantes marcados como fabricante_stock=True.

    Esta lista será usada para filtrar los artículos dentro del query SAP B1.
    """

    fabricantes_considerados = (
        df_fabricantes
        .loc[
            df_fabricantes["fabricante_stock"] == True,
            "marca_fabricante"
        ]
        .dropna()
        .astype(str)
        .str.strip()
    )

    fabricantes_considerados = fabricantes_considerados[
        fabricantes_considerados != ""
    ]

    return fabricantes_considerados.unique().tolist()


def construir_condicion_fabricantes_sql(
    fabricantes_considerados,
    columna_sql="TM.FirmName",
    usar_like=True
):
    """
    Construye la condición SQL dinámica para fabricantes.

    Retorna:
    - condiciones_fabricantes
    - params_fabricantes

    Ejemplo de salida:
    condiciones_fabricantes:
        TM.FirmName LIKE :fabricante_0 OR TM.FirmName LIKE :fabricante_1

    params_fabricantes:
        {
            "fabricante_0": "%NTN%",
            "fabricante_1": "%SIEMENS%"
        }

    Se usan parámetros nombrados para evitar insertar directamente valores
    dentro del SQL.
    """

    if not fabricantes_considerados:
        raise ValueError(
            "La lista de fabricantes considerados está vacía. "
            "Revisa el archivo de fabricantes y la columna fabricante_stock."
        )

    condiciones = []
    params = {}

    for indice, fabricante in enumerate(fabricantes_considerados):
        nombre_parametro = f"fabricante_{indice}"

        if usar_like:
            condiciones.append(
                f"{columna_sql} LIKE :{nombre_parametro}"
            )
            params[nombre_parametro] = f"%{fabricante}%"
        else:
            condiciones.append(
                f"{columna_sql} = :{nombre_parametro}"
            )
            params[nombre_parametro] = fabricante

    condiciones_fabricantes = " OR ".join(condiciones)

    return condiciones_fabricantes, params


def obtener_mapa_cobertura_por_fabricante(df_fabricantes):
    """
    Construye un diccionario:

    marca_fabricante -> meses_objetivo_cobertura

    Este mapa será útil más adelante para asignar meses de cobertura objetivo
    al dataframe final.
    """

    df_temp = df_fabricantes.dropna(
        subset=["meses_objetivo_cobertura"]
    ).copy()

    mapa_cobertura = dict(
        zip(
            df_temp["marca_fabricante"],
            df_temp["meses_objetivo_cobertura"]
        )
    )

    return mapa_cobertura


def main():
    """
    Prueba directa del módulo manufacturer_params.py.
    """

    project_root = Path(__file__).resolve().parents[3]

    ruta_fabricantes = (
        project_root
        / "forecast_app"
        / "data"
        / "input"
        / "fabricantes_repuestos_cerosa.xlsx"
    )

    print("=" * 80)
    print("PRUEBA MANUFACTURER PARAMS")
    print("=" * 80)

    print("Ruta fabricantes:", ruta_fabricantes)
    print("Existe archivo:", ruta_fabricantes.exists())

    df_fabricantes = cargar_fabricantes_parametrizados(
        ruta_fabricantes=ruta_fabricantes
    )

    fabricantes_considerados = obtener_fabricantes_considerados(
        df_fabricantes=df_fabricantes
    )

    condiciones_fabricantes, params_fabricantes = construir_condicion_fabricantes_sql(
        fabricantes_considerados=fabricantes_considerados
    )

    mapa_cobertura = obtener_mapa_cobertura_por_fabricante(
        df_fabricantes=df_fabricantes
    )

    print("\nArchivo cargado correctamente ✅")
    print("Filas fabricantes:", df_fabricantes.shape[0])
    print("Columnas fabricantes:", df_fabricantes.shape[1])

    print("\nFabricantes considerados stock:")
    print(len(fabricantes_considerados))

    print("\nPrimeros 10 fabricantes considerados:")
    for fabricante in fabricantes_considerados[:10]:
        print("-", fabricante)

    print("\nCondición SQL generada, primeros 500 caracteres:")
    print(condiciones_fabricantes[:500])

    print("\nPrimeros parámetros:")
    primeros_params = dict(list(params_fabricantes.items())[:5])
    print(primeros_params)

    print("\nFabricantes con meses objetivo de cobertura:")
    print(len(mapa_cobertura))


if __name__ == "__main__":
    main()
