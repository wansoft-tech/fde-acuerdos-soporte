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

---

# PE3: RAG con permisos y búsqueda híbrida

## Tamaño de fragmento: `seccion_600`

Se compararon dos configuraciones sobre los 13 documentos del cliente:

| Configuración | Cómo corta | Fragmentos | Recall@3 (6 normales, híbrida) | Códigos: vectorial sola falla e híbrida acierta |
|---|---|---|---|---|
| `seccion_600` | por sección (`##`), hasta 600 caracteres con 100 de solapamiento | 54 | 6 de 6 | 2 de 22 |
| `fijo_250` | ventana corrida de 250 caracteres con 50 de solapamiento | 56 | 6 de 6 | 0 de 22 |

- **Empatan en recall.** Con 13 documentos y los embeddings de Gemini, las dos encuentran el documento correcto en las 6 preguntas normales. El criterio de desempate fijado antes de medir es la cantidad de fragmentos (menos texto para el modelo): gana `seccion_600`.
- **Por qué además conviene.** En estos documentos cada sección es un acuerdo, un producto o un ticket. Cortar por sección deja cada acuerdo entero en un fragmento, y la cita literal sale completa. La ventana fija corta en medio de una oración ("…y el soporte continuo") y junta dos productos en un mismo fragmento, que es justo lo que confunde cuando el código cambia en un dígito.
- **El costo.** Con `seccion_600` la búsqueda solo vectorial falla en 2 consultas por código ("CC-02" y "FAC-04", los reportes escritos sin el prefijo `REP-`). La híbrida las corrige. Con fragmentos por sección, BM25 no es opcional.

## Búsqueda híbrida

- Vectorial (`gemini-embedding-001`, 768 dimensiones, `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY`) + BM25 (`rank_bm25`), fusionadas con Reciprocal Rank Fusion (k = 60): se combinan posiciones, no puntajes con escalas distintas.
- El tokenizador de BM25 conserva los códigos con guion (`rep-cob-07`) y también sus partes (`cob`, `07`), para que la consulta "cob 07" o "0415" encuentre el código.
- **Cómo se eligieron los ejemplos.** En la primera versión del corpus (12 documentos) la vectorial acertaba en todas las consultas por código a nivel de documento. Siguiendo el criterio del notebook de clase, se sumó el historial de tickets, que la PE1 ya listaba como fuente, y se midieron **todos** los códigos visibles para el cliente, completos y sin prefijo (22 consultas). No se eligieron a mano.

## Permisos

- Cada fragmento lleva `lee_consultor` y `lee_cliente`. El filtro va en el `where` de la consulta a ChromaDB, tanto en la búsqueda vectorial como al traer el corpus de BM25: un fragmento que el rol no puede leer nunca sale de la base, así que no puede aparecer en los resultados ni en el prompt.
- Un documento sin roles declarados no se ingiere (nunca se asume que algo es público).
- Cada cliente tiene su colección (`laq_seccion_600`) y el filtro incluye además el código de cliente.
- Pruebas: 40 casos sin red, con un test por rol (cliente, consultor), rol inválido, otro cliente y un espía que verifica que el `where` viaja en la consulta a Chroma.

## Respuesta con fuentes y `requiere_humano`

- El modelo recibe solo los fragmentos recuperados y devuelve la `Salida` de la PE2 más `evidencia` y `citas`.
- Cada cita tiene que aparecer textual en un fragmento recuperado. Si no, la salida se trata como inválida y se reintenta (el mismo mecanismo de la PE2). Las fuentes las arma el código a partir de los metadatos del fragmento citado, no el modelo.
- `evidencia` tiene tres valores: `completa`, `parcial` o `ninguna`. Con `parcial` o `ninguna`, `requiere_humano = true`. Con `ninguna` la respuesta es "No encontré un acuerdo sobre esto en los documentos" y no se muestran fuentes.
- **Por qué tres valores y no un booleano.** En la primera corrida (`resultados/rag-20261129-0006`), con `hay_evidencia` verdadero o falso, las dos preguntas restringidas volvieron con `requiere_humano = false`: el modelo respondía la parte pública (que el saldo anterior se había aceptado en mayo) y no las horas ni el costo, pero lo marcaba como respuesta completa. Con tres valores (`resultados/rag-20261129-0008`) las dos derivan a una persona. No hubo fuga en ninguna de las dos corridas.

## ChromaDB o Pinecone

ChromaDB alcanza para este caso: un cliente, 13 documentos, unos 50 fragmentos, base local en `.chroma/` y sin costo. Se elegiría **Pinecone** cuando el servicio pase a muchos clientes de Wansoft a la vez:

- **Aislamiento por cliente sin operar infraestructura:** un namespace por cliente, con el filtro de metadatos igual que hoy.
- **Volumen y concurrencia:** miles de documentos por cliente (historial completo de tickets, mails, actas) y varios consultores consultando al mismo tiempo, con latencia estable.
- **Servicio administrado:** respaldo, réplicas y disponibilidad sin mantener un servidor de Chroma.

El costo es una dependencia externa y un servicio pago; mientras el volumen sea el de un cliente, ChromaDB local es más simple y suficiente.

---

# PE4: agente con LangGraph, MCP y aprobación humana

## Por qué un agente y no un flujo fijo

Las consultas de soporte que dependen de lo acordado no siguen un orden único. "¿El REP-COB-07 estaba en el alcance?" se resuelve solo con documentos; "¿en qué estado está el 4604?" solo con el sistema; "clasificá el 4602" necesita las dos cosas y después una escritura; "revisá los tickets abiertos" necesita recorrer varios. Un flujo fijo (buscar → responder) obliga a hacer siempre todos los pasos o a escribir una rama por tipo de consulta. El agente elige la herramienta en cada paso según lo que ya encontró, y el grafo le pone los límites: cuántos pasos puede dar, qué herramientas tiene según el rol y qué acciones necesitan a una persona.

## Qué acciones exigen aprobación y por qué

- **La regla vive en el servidor, no en una lista del grafo.** Toda herramienta que el servidor MCP no marque como de solo lectura (`readOnlyHint`) se trata como escritura y pausa el grafo: una herramienta de escritura nueva queda protegida por defecto (hay una prueba para eso).
- **`registrar_clasificacion` siempre pasa por aprobación.** Es la única que escribe en el sistema del cliente, y la clasificación decide si el arreglo se hace sin cargo (retrabajo) o se cotiza (cambio de alcance): tiene efecto económico y en la relación con el cliente. Es la historia H2 de la PE1: el ticket queda como propuesta hasta que el consultor lo aprueba, y el sistema guarda quién lo aprobó y cuándo.
- **Las lecturas no** (`buscar_documentos`, `consultar_ticket`, `listar_tickets`): no cambian nada y frenarlas haría el agente inútil.
- **Antes de molestar a la persona**, el grafo verifica que la cita esté textual en un fragmento que `buscar_documentos` devolvió en esa conversación. Una clasificación sin respaldo verificable ni siquiera llega a pedir aprobación: el error vuelve al modelo.
- **El respaldo tiene que ser un documento de acuerdo.** En el contrato del servidor, `documento_respaldo` solo admite el alcance, las actas, el procedimiento, el catálogo y el maestro de productos. Los tickets y el historial son antecedentes (sirven para decidir, no para respaldar) y los documentos internos el cliente nunca los firmó. El grafo valida los argumentos contra el esquema antes de pedir aprobación.
- **La aprobación sigue siendo necesaria aunque el respaldo sea válido.** En el ticket 4601 el agente propuso retrabajo con una cita correcta del alcance, pero en el historial había un caso igual que fue un error de uso: decidir si hay que preguntarle primero al cliente es trabajo de la persona.
- **`aprobado_por` lo completa el grafo** con quien aprobó, no el modelo.
- **El rol cliente no recibe herramientas del sistema ni de escritura**: solo `buscar_documentos`, con el filtro de permisos de la PE3. Las herramientas se arman según el usuario del estado, que fija la aplicación, no el modelo.

## Cómo se eligió el límite de pasos

Un paso es una vuelta por `decidir` (una llamada al modelo). En las conversaciones de ejemplo finales (`resultados/agente-ejemplos-20261227-0013.md`), una consulta se resolvió en 2 pasos (buscar o consultar, y responder) y una acción en 5: consultar el ticket, buscar el acuerdo, revisar antecedentes, pedir la escritura y, después de la decisión, responder. Con la primera versión de las descripciones una acción llevaba 3 o 4; revisar antecedentes sumó un paso.

El límite por defecto es **8**: deja margen para una búsqueda más o una corrección después de un bloqueo (cita no textual, respaldo que no es un acuerdo) y corta antes de que un agente en bucle gaste llamadas sin avanzar. Era 6 hasta que la medición mostró que una acción ya usaba 5. Se configura por conversación (`--max-pasos`, `max_pasos` en la configuración del thread, o `MAX_PASOS`). Al llegar al límite, el agente no llama más al modelo, no ejecuta nada pendiente y responde qué alcanzó a hacer; la conversación 5 lo muestra con un máximo de 2.

## Servidor MCP propio

- **`buscar_documentos` queda fuera del servidor MCP, a propósito.** El RAG filtra por el rol del usuario (PE3). Si fuera una herramienta MCP, el rol tendría que viajar como parámetro, y los parámetros los completa el modelo: una consulta podría pedir `rol=consultor`. Como herramienta del agente, el rol lo toma del estado, que fija la aplicación. El servidor MCP expone el sistema del cliente, que es lo que en la PE5 pasa a ser legacy.
- Un recurso MCP de solo lectura (`tickets://sin-clasificar`) da contexto sin pasar por una herramienta.

- Tres herramientas con parámetros tipados (enteros con rango, valores cerrados con `Literal`, textos con largo mínimo) y anotaciones MCP de lectura y escritura.
- Las descripciones dicen cuándo usar cada una y qué devuelven; la de escritura empieza con "ESCRITURA" y pide buscar la evidencia antes.
- El sistema del cliente es una base SQLite (`src/sistema/tickets.py`). El servidor solo llama a esas funciones: en la PE5 se reemplaza el sistema por la integración real sin cambiar el contrato de las herramientas.

## Estado persistente

El checkpointer es SQLite (`.estado/checkpoints.sqlite`). Cuando el grafo se pausa para pedir aprobación, el proceso termina y el estado queda guardado; otro proceso lo retoma con el mismo `thread_id` y la decisión de la persona.
