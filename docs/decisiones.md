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
