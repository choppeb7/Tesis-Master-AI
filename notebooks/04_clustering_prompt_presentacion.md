# Prompt para la presentación del Pipeline 04

Crea una presentación PowerPoint en español de **9 diapositivas** para la defensa de un Trabajo de Fin de Máster en Inteligencia Artificial. Explica cómo se pasa del historial mensual de ventas a una segmentación de la demanda de repuestos con K-Means. Usa el Notebook 04 recién ejecutado y las tablas y figuras oficiales de los pipelines 03 y 04 de la misma corrida. Obtén de esas fuentes los recuentos, fechas y métricas. Si detectas discrepancias entre las fuentes, indica qué cifra o figura requiere verificación.

Cada diapositiva debe tener un título que comunique el hallazgo, hasta tres puntos breves y una figura o tabla cuando aporte evidencia. En los pies de figura incluye el grupo, el tamaño de muestra y la unidad o métrica. Agrega notas breves para la defensa oral. Dedica las diapositivas a explicar qué se observa, qué decisión motivó y qué puede concluirse de esa evidencia.

## 1. Objetivo, población y corte temporal

Muestra el paso del universo del Pipeline 02 a los artículos elegibles para forecast automático que entran al Pipeline 03. Resume las exclusiones principales y el tamaño de los grupos Unidades y Dimensionales. Explica por qué se ajusta un modelo independiente para cada grupo. Distingue el historial de ventas utilizado para la elegibilidad, la ventana de entrenamiento de la que derivan las variables y los meses reservados para evaluación. Identifica los periodos exactos de la corrida.

## 2. Punto de partida del clustering: feature engineering

Muestra el flujo **ventas mensuales por artículo → variables de comportamiento calculadas sobre entrenamiento → matriz candidata para clustering**. Explica que las columnas mensuales son la materia prima. Cuando el historial tiene 24 meses, esas son 24 columnas de ventas. Verifica por separado cuántas variables candidatas se construyeron. En la configuración revisada son **22**, cuatro agregados de entrenamiento y 18 variables calculadas por la función de feature engineering.

Agrupa las variables por su comportamiento en la diapositiva. Incluye el inventario completo en las notas o en un anexo si se solicita:

- **Volumen e intensidad.** `total_unidades_vendidas_train`, `venta_promedio_mensual_train`, `venta_maxima_mensual_train`, `venta_mediana_mensual_train` y `venta_promedio_meses_con_venta_train`.
- **Frecuencia, intermitencia y recencia.** `meses_con_venta_train`, `frecuencia_venta_train_pct`, `porcentaje_meses_sin_venta_train`, `adi_train`, `max_meses_consecutivos_sin_venta_train` y `meses_desde_ultima_venta_train`.
- **Dispersión y picos.** `desviacion_std_venta_train`, `coeficiente_variacion_venta_train`, `iqr_venta_train`, `cv_meses_con_venta_train`, `cantidad_meses_pico_train`, `ratio_max_vs_promedio_train` e `indice_concentracion_picos_train`.
- **Evolución y estacionalidad.** `pendiente_tendencia_train`, `venta_promedio_reciente_last_6m_train`, `ratio_venta_reciente_6m_train` y `correlacion_estacional_12m`.

Aclara que la recencia se mide desde el último mes del entrenamiento y que el ratio reciente compara los últimos seis meses de entrenamiento con el promedio de esa misma ventana.

## 3. Distribución original de las variables

Muestra histogramas o boxplots **antes de winsorizar, transformar y escalar**, con paneles comparables para Unidades y Dimensionales. Prioriza el total vendido en entrenamiento como ejemplo de cola larga, y los meses desde la última venta como ejemplo de una variable cuyo tratamiento puede diferir por grupo. Cuantifica lo que se observa con mediana, p95, máximo, asimetría (*skewness*), curtosis en exceso e IQR cuando estén disponibles. Usa la tabla de distribución del notebook para respaldar las cifras y señala el riesgo de que el volumen absoluto domine las distancias. Vincula la exclusión del volumen con el experimento de sensibilidad del 04. Presenta la decisión y sus motivos documentados, sin atribuirle una mejora de desempeño que no se haya medido.

## 4. Heatmap global de correlación y selección de variables

Muestra el **heatmap de Pearson del Pipeline 03**, calculado antes de separar los grupos. Explica el umbral de correlación absoluta de **0,85** y señala uno o dos pares del gráfico con los coeficientes observados. Por ejemplo, verifica el par meses con venta y frecuencia de venta, cuyo coeficiente es +1 cuando ambas se derivan del mismo conteo y la ventana es fija. Identifica qué variable se conservó y cuál se descartó.

Explica el recorrido **22 candidatas → 21 en el heatmap → 9 seleccionadas → 7 usadas en K-Means**, si los recuentos coinciden con la corrida. La variable constante fue `correlacion_estacional_12m` en la corrida de referencia. De las 21 restantes, 12 se descartaron por correlación. En el Pipeline 04 se excluyeron además `total_unidades_vendidas_train` y `pendiente_tendencia_train` como parte del experimento de sensibilidad. Muestra las siete variables efectivas en las notas, usando los nombres de la matriz escalada.

## 5. Reglas de preprocesamiento y evidencia por grupo

Muestra una tabla corta con **variable, grupo, skewness, curtosis en exceso, IQR, winsorización, tipo de transformación y RobustScaler**. Usa la asimetría para describir la dirección y magnitud del sesgo, la curtosis en exceso para indicar el peso de las colas y el IQR para describir la dispersión central. Para al menos una misma variable en los dos grupos, conecta el diagnóstico con la regla activada y el tratamiento registrado. Verifica `meses_desde_ultima_venta_train` como ejemplo y, si el reporte confirma el recorte, indica los límites y el número de valores afectados.

Incluye la secuencia **diagnóstico por variable y grupo → winsorización condicional → nuevo diagnóstico → transformación condicional → RobustScaler por grupo**. Conserva estas reglas en las notas de defensa:

- Con winsorización habilitada, se requiere **IQR > 0** y al menos una condición, **|skewness| > 2** o **curtosis en exceso ≥ 5**. Los límites son **Q1 − 2 × IQR** y **Q3 + 2 × IQR**. En series originalmente no negativas, el límite inferior se acota a cero. El recorte conserva los artículos.
- Con el diagnóstico posterior al recorte, **Yeo-Johnson** aplica a series con negativos cuando **|skewness| ≥ 1** o **curtosis en exceso ≥ 5**. **log1p** aplica a series no negativas cuando **skewness ≥ 1** o **curtosis en exceso ≥ 5**. Indica cuáles técnicas se aplicaron en la corrida y cuáles quedaron disponibles en la regla.
- **RobustScaler** centra por la mediana y escala por el IQR de cada grupo. K-Means ajusta centroides y asigna artículos por distancia euclídea en esa representación.

## 6. Elección de K

Usa el codo de inercia y la curva de silueta para explicar la selección por grupo. Reporta el rango evaluado y el límite operativo de **4** si la configuración de la corrida lo confirma. Explica que entre los K prácticos se consideran los que están a **0,02** puntos o menos de la mejor silueta y se prioriza la proximidad al codo. Cuantifica cuánto cambia la silueta entre el K con mejor valor y el elegido. Usa Davies-Bouldin y Calinski-Harabasz como evidencia complementaria. Reserva para las notas la semilla y el número de inicializaciones.

## 7. Separación y estabilidad

Muestra el PCA de ambos grupos con los colores del agrupamiento. Indica que K-Means se ajustó sobre las variables escaladas y que el PCA se usó para visualizar la partición. Reporta únicamente la varianza explicada por los componentes que aparecen en la figura. Describe separación, proximidad o solapamiento. Distingue la silueta, que mide separación interna, del ARI, que mide el acuerdo de las particiones entre semillas en este experimento.

## 8. Perfiles interpretables de demanda

Usa el heatmap de perfiles, los boxplots o la tabla de perfiles para comparar ejemplos de Unidades y Dimensionales. Elige contrastes respaldados por cifras, como frecuencia, variabilidad, recencia o rachas sin venta. Identifica los clústeres, sus tamaños y la referencia con la que comparas. Propón nombres operativos solo cuando las variables y los perfiles los respalden.

## 9. Conclusiones y límites

Cierra con tres mensajes breves. Resume qué estructura de demanda se observó, qué utilidad operativa pueden tener los perfiles y qué queda por validar. Limita las conclusiones a los artículos analizados y vincula cada afirmación con una tabla o figura. Deja el efecto sobre la precisión del pronóstico como una hipótesis que debe contrastarse con los resultados del Pipeline 05.
