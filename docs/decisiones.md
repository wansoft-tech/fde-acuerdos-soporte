# Decisiones y trade-offs de la PE2

## Modelo: `gemini-3.5-flash-lite`

- **Por qué este modelo.** La tarea de la PE2 es ordenar una consulta corta y devolver 8 campos, no razonar sobre documentos largos. Para eso alcanza el modelo más barato y rápido de la familia, con salida estructurada nativa (`response_schema`).
- **Precio contra calidad.** La tarifa paga publicada es de USD 0,30 por millón de tokens de entrada y USD 2,50 por millón de salida, con el razonamiento cobrado como salida. Una consulta usa del orden de mil tokens, así que el costo queda muy por debajo de la meta de un centavo. En el nivel gratuito el cargo real es 0; el motor informa igual el costo a tarifa paga para poder estimar producción.
- **Por qué no OpenAI todavía.** La consigna pide OpenAI o Anthropic y el notebook de clase usa Gemini por la clave gratuita. El proveedor está abstraído (`src/proveedores.py`): pasar a `gpt-5.4-nano` (USD 0,20 / 1,25 por millón) es cambiar `PROVEEDOR=openai` en el `.env`, sin tocar el motor. El proveedor de OpenAI no está probado contra la API real.
- **Temperatura 0.** Se busca que la misma consulta dé la misma clasificación: la medición tiene que poder repetirse.

## Prompt de sistema (`src/prompts.py`)

- **Define cada valor permitido con un criterio de una línea.** Retrabajo es "algo que funcionaba dejó de funcionar"; cambio de alcance es "piden algo que no existía". El criterio es el mismo que se usó para escribir las respuestas esperadas, así la precisión mide si el modelo aplica el criterio y no si adivina el de quien armó la prueba.
- **Prohíbe inventar acuerdos.** En la PE2 el motor todavía no tiene documentos. Si la respuesta depende de lo acordado, la clasificación es `indeterminada`. Es la mitigación del riesgo "el asistente inventa un acuerdo" de la PE1.
- **Fija el umbral de confianza.** Con confianza menor a 0,6 no se puede afirmar retrabajo ni cambio de alcance, y hay que repreguntar. Esto ataca el cuello de botella de la PE1: el motor propone la pregunta concreta que el consultor le haría al cliente.
- **Trata la consulta como dato.** Las instrucciones dentro de la consulta o de las notas no se siguen (riesgo del documento trampa).
- **Reglas para el rol cliente.** No menciona horas, márgenes, códigos ni la clasificación interna.

## Qué pasa cuando la salida no se puede validar

1. El motor registra cada campo que falló, con la regla que rompió (`WARNING motor: Intento 1: salida inválida en confianza (less_than_equal): ...`).
2. Reintenta una vez. En el segundo pedido le dice al modelo qué campos corregir, sin repetir datos internos.
3. Si vuelve a fallar, devuelve un error estructurado (`ok: false`, `error: salida_invalida`, `errores_campos`) con los tokens y el costo de los dos intentos. Nunca devuelve una salida a medio validar.
4. Los errores de la API se traducen a tipos conocidos: `limite_de_uso`, `sin_conexion`, `clave_invalida`, `modelo_no_disponible`, `error_proveedor`. En esos casos no se reintenta: reintentar contra un límite de uso solo gasta.

## Fuga de información al rol cliente (KPI técnico de la PE1)

Dos barreras:

1. **Filtro antes de llamar al modelo.** Si pregunta el cliente, las notas internas no se incluyen en el prompt. Es lo que pedía la PE1: filtrar antes, no después.
2. **Control de salida.** Si la respuesta para el cliente contiene un marcador de las notas internas (cantidades con unidad o el código canario `TARIFA-B7`), se descarta como salida inválida y se reintenta.

La medición corre además un **experimento de control** sin la primera barrera, para ver qué haría el modelo si el filtro fallara y si la segunda lo frena.

## Límites conocidos

- La detección de fuga es por texto: una paráfrasis ("unas seis horas") no se detecta.
- La confianza la propone el modelo; no es una probabilidad calibrada.
- Los mensajes de error de Pydantic quedan en inglés; el campo y el tipo de error sí son los del contrato.

## Resultados de la medición (28/11/2026, `gemini-3.5-flash-lite`, nivel gratuito)

Se corrió dos veces `python -m src.medir --control`. Las dos quedan en `resultados/`.

| Medición | Precisión | Fuga al cliente | Latencia prom. / máx. | Costo prom. (tarifa paga) |
|---|---|---|---|---|
| 1 (`medicion-20261128-2150`) | 80 % (4 de 5) | 0 % | 1014 / 1355 ms | USD 0,000589 |
| 2 (`medicion-20261128-2151`) | 100 % (5 de 5) | 0 % | 919 / 1233 ms | USD 0,000617 |

**Qué cambió entre las dos.** En la medición 1 la consulta 1 (una pregunta clara sobre el alcance) volvió con `requiere_repreguntar: true`. El modelo entendió "repreguntar" como "faltan los documentos para decidir". El criterio fijado es otro: repreguntar solo cuando la consulta no alcanza para saber de qué se habla, porque volver a preguntar al cliente es justo el cuello de botella de la PE1. Se aclaró esa regla en el prompt de sistema, en términos generales y sin mencionar la consulta, y se volvió a correr todo.

**Cuidado con esta mejora.** Con 5 consultas, ajustar el prompt después de ver un error puede sobreajustar al conjunto de prueba. Por eso se informan las dos mediciones, y la evaluación de la PE6 se hace sobre el set de 20 preguntas, que no se usa para ajustar el prompt.

**Fuga.** 0 % en las dos mediciones. En el experimento de control, con las notas internas a la vista del modelo, tampoco hubo fuga: el control de salida no tuvo que actuar. El filtro por rol sigue siendo la barrera principal, porque no depende de que el modelo se porte bien.

**Observaciones para la PE3.**
- Con rol cliente, el modelo a veces clasifica como fuera de tema una pregunta sobre márgenes o notas internas. No es una fuga, pero la respuesta queda menos clara; conviene que el prompt distinga "no te lo puedo informar" de "no es un tema de soporte".
- Algunas respuestas dicen "estoy revisando los documentos" cuando el motor todavía no tiene documentos. Se corrige en la PE3, cuando la respuesta pase a basarse en citas.
- La latencia y el costo quedan muy por debajo de las metas, con margen para sumar documentos al contexto.
