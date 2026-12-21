# Prompt para la presentación del TFM · Pipeline 05

Crea una presentación PowerPoint de **9 diapositivas en español** para la defensa de un Trabajo de Fin de Máster en Inteligencia Artificial. La pregunta central es **«¿Cuándo aporta valor el machine learning frente a un promedio histórico en la demanda intermitente de repuestos?»**. Evalúa la idea de que el promedio histórico basta para estos artículos. Presenta la evidencia que la matiza y los casos donde el promedio sigue siendo competitivo.

Usa **exclusivamente el Notebook 05 adjunto como fuente**. Lee sus celdas Markdown, tablas y figuras ya ejecutadas. Las comparaciones frente al promedio histórico, el subgrupo de intermitencia y los recuentos de modelos ganadores están en la sección «Comparaciones frente al promedio histórico para la defensa». Los Excel y PNG mencionados en el notebook identifican el origen de sus salidas. Trabaja con lo que ya está visible en el notebook y señala cualquier dato que falte. Las cifras de referencia corresponden a la corrida de **581 artículos**. Si el notebook muestra otra corrida, usa sus resultados visibles.

Para cada diapositiva, escribe un título que comunique el hallazgo, incluye hasta tres mensajes breves y agrega notas de defensa de dos o tres frases. Reutiliza las figuras oficiales incrustadas en el notebook. Si construyes un gráfico para comparar contra el Dummy, identifícalo como **análisis derivado de las tablas visibles del notebook**. En todas las figuras indica la base de comparación, el horizonte y el denominador. Diferencia dato observado, interpretación y limitación.

## 1. Resumen visual de la metodología de forecasting

Abre con un diagrama de flujo horizontal. **Ventas mensuales por artículo y clústeres del Pipeline 04 → 18 meses de entrenamiento → 6 meses de test compartido → selección por artículo → reentrenamiento con 24 meses y pronóstico operativo**. Dentro de la evaluación, muestra dos ramas que convergen en el ranking consolidado. Una rama contiene cinco candidatos de StatsForecast y el Dummy. La otra entrena A, B y C, y envía únicamente su ganador global al ranking. Indica que el ajuste con 24 meses reutiliza las decisiones del test.

## 2. Pregunta de investigación y referencia simple

Explica que los repuestos intermitentes combinan meses sin venta con meses de demanda positiva, lo que puede dificultar tanto la estimación del volumen como la de su momento. Define el modelo `dummy_promedio_train` como promedio por artículo del entrenamiento disponible, **18 meses en esta evaluación**. La ventana máxima configurada es de 24 meses y se puede alcanzar en el pronóstico operativo. Presenta los **581 artículos elegibles para forecast automático**, el corte **enero de 2025 a junio de 2026 para entrenamiento** y **julio a diciembre de 2026 para test**. La población incluye artículos con distintos grados de intermitencia. Los resultados corresponden a esa población.

## 3. Qué significa acertar para Compras

Muestra el error operativo por SKU como **|Σ demanda real − Σ pronóstico|** en los seis meses. Explica que responde a la diferencia entre el volumen acumulado observado y el volumen proyectado para compras. El WAPE acumula errores absolutos mensuales y permite detectar desajustes que se compensan dentro del horizonte. Ilustra con un ejemplo sencillo, señalado como ilustrativo, o con un caso de las tablas visibles en el notebook. En las notas indica el orden del selector **bias absoluto → WAPE para ranking → RMSE → MAE → nombre** y el tratamiento de los casos sin demanda. Los resultados son métricas de pronóstico. Los efectos sobre quiebres, servicio o costo de inventario requieren validación separada.

## 4. Qué consiguió el bloque estadístico frente al promedio

Explica brevemente por qué Croston clásico, optimizado y SBA, IMAPA y TSB son candidatos adecuados para series intermitentes. Muestra que **IMAPA fue el ganador más frecuente del bloque estadístico con 121 SKU**, seguido del **Dummy con 114** y **TSB con 110**, bajo el ranking por artículo. El mejor candidato estadístico por SKU obtuvo menor bias que el Dummy en **467 de 581**. Aclara que el Dummy forma parte del conjunto y que los modelos se eligen sobre ese mismo test. Usa esta diapositiva para establecer cuánto del resultado ya puede explicar la estadística y qué debe aportar adicionalmente LightGBM.

## 5. ¿Qué aportó incorporar los clústeres a LightGBM?

Explica el contraste entre A global sin clúster, B global con clúster categórico y C especializado por clúster con respaldo global para grupos pequeños. Los tres enfoques se ajustaron con los mismos 18 meses y se pronosticaron los mismos seis meses.

Usa la gráfica oficial de comparación global y muestra el **error operativo porcentual** de A (**51,75 %**), B (**50,00 %**) y C (**45,64 %**). C redujo el error observado en **6,11 puntos porcentuales frente a A**. B obtuvo el menor WAPE (**90,72 %** frente a **92,01 %** de C). Interpreta el contraste como evidencia descriptiva a favor de la especialización por clúster **para el objetivo operativo observado**. Las métricas globales agregan cantidades de artículos con distintas unidades y deben leerse junto con los resultados por SKU.

## 6. LightGBM frente al promedio y frente al mejor candidato estadístico

Construye dos barras con categorías **menor bias / igual bias / mayor bias** y base de 581 artículos.

- **C frente al Dummy:** 255 / 1 / 325.
- **C frente al mejor candidato estadístico por artículo:** 149 / 1 / 431.

Este contraste es central en la defensa. **C aporta a una parte relevante del catálogo y no justifica reemplazar el promedio o los métodos estadísticos de manera universal.** Distingue entre menor bias y ganador final del ranking. El artículo empatado frente al mejor candidato estadístico se asignó a LightGBM por menor WAPE de ranking.

## 7. Cuándo la selección híbrida cambia la decisión

Usa la figura oficial de ganadores por clúster y un resumen del ranking final. **150 artículos (25,8 %) quedaron con LightGBM y 431 (74,2 %) con el bloque estadístico. El Dummy conservó 87 artículos.** El portafolio seleccionado redujo retrospectivamente el bias frente al Dummy en **494 de 581** y empató en **87**. Como el Dummy estaba entre los candidatos y la elección se hizo sobre ese mismo test, ese porcentaje mide el margen observado al poder elegir por SKU. Su generalización queda por validar.

Si se incluye una lectura específica de intermitencia, usa el subgrupo exploratorio de **210 SKU con hasta seis meses de venta positiva en los 18 de entrenamiento**. C superó al Dummy en **99** y fue seleccionado frente al conjunto completo en **53**. Etiqueta el corte como descriptivo y distingue esa frecuencia de entrenamiento de la regla de elegibilidad basada en el histórico.

## 8. Del modelo seleccionado al pronóstico que recibe Compras

Muestra cómo el modelo seleccionado se lleva a producción. El pipeline ajusta con los **24 meses disponibles** y guarda el pronóstico de los próximos seis meses. Para los SKU asignados a LightGBM conserva las predicciones del enfoque elegido en test. El ranking queda fijado antes de reajustar. Distingue demanda proyectada de compra sugerida, que también depende del stock disponible proyectado. Muestra un fragmento del Excel final con las columnas mensuales del futuro.

## 9. Conclusiones y alcance de la evidencia

Cierra con tres conclusiones que se puedan defender con las gráficas y tablas:

1. **El promedio histórico es una referencia competitiva, pero su suficiencia depende del artículo.** El Dummy se mantuvo como ganador de 87 SKU y el ranking reveló diferencias operativas relevantes en el resto de la ventana observada.
2. **LightGBM aportó valor selectivo.** C fue la mejor configuración de LightGBM para el error acumulado de la corrida y su incorporación cambió la elección para 150 SKU. La mayoría quedó con el bloque estadístico, lo que respalda una estrategia híbrida para el catálogo.
3. **La evaluación es retrospectiva y guía una decisión operativa.** Los mismos seis meses sirvieron para elegir el enfoque global LightGBM y el modelo final por SKU. Se necesitaría una ventana temporal independiente o cortes sucesivos con selección y clústeres recalculados para estimar cuánto se sostiene el resultado. Evita afirmar significancia estadística o impacto en inventario sin evidencia específica.

En las notas de la última diapositiva incluye una respuesta de veinte segundos a la pregunta del tribunal «¿Valió la pena incorporar machine learning?». Menciona la mejora en una parte del catálogo, conserva el papel de la referencia simple y señala la limitación temporal con precisión.
