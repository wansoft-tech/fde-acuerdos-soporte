# Bitácora del asistente de código (PE4)

El servidor MCP, el agente y las pruebas se construyeron con Claude Code como asistente de código, trabajando sobre este repositorio.

## Prompts

### Prompt 1
- **Qué pedí:** la consigna completa de la PE4 pegada en el chat: agente en LangGraph con estado `mensajes`, `usuario`, `pasos` y `pendiente_aprobacion`; servidor MCP propio con al menos 2 herramientas tipadas (una de lectura y una de escritura); sistema del cliente simulado en SQLite; script cliente que liste las herramientas y llame a una; descripciones claras para que el modelo elija bien.
- **Qué devolvió y qué usé:** el sistema simulado (`src/sistema/tickets.py`), el servidor MCP con `consultar_ticket`, `listar_tickets` y `registrar_clasificacion` (`src/mcp_servidor/servidor.py`), el script cliente, el grafo y las pruebas. Lo usé completo después de correr el cliente MCP y las 5 conversaciones.

### Prompt 2
- **Qué pedí:** "Revisá las descripciones de las herramientas del servidor MCP y mejoralas para que el modelo no clasifique sin revisar el historial de tickets parecidos." Venía de la conversación retomada del ticket 4601: el agente propuso retrabajo aunque en el historial había un caso igual (4490) que había sido un filtro mal puesto.
- **Qué devolvió y qué usé:** descripciones nuevas en `src/mcp_servidor/servidor.py`. `registrar_clasificacion` pide, antes de escribir y en orden, consultar el ticket, buscar el acuerdo y buscar antecedentes (historial de tickets y `listar_tickets(estado="cerrado")`), y no registrar si un caso parecido se resolvió sin cambios en el sistema. `consultar_ticket` aclara que no trae antecedentes y dónde buscarlos; `listar_tickets` explica que los cerrados sirven de antecedente. Se agregó una prueba que verifica esas indicaciones.
- **Resultado medido (dos corridas del caso 4601):** en las dos el agente revisó los tickets cerrados y el historial, y encontró el 4490 (antes no lo hacía). En una no registró nada y explicó el antecedente; en la otra igual propuso retrabajo usando el texto del 4490 como cita, y quedó frenado en la aprobación humana. La descripción mejora el proceso, pero no garantiza la decisión.

### Prompt 3
- **Qué pedí:** "Hacé que registrar_clasificacion solo acepte como respaldo documentos de acuerdo." En una corrida del prompt 2 el agente había usado como respaldo el texto de un ticket del historial.
- **Qué devolvió y qué usé:** en el servidor MCP, `documento_respaldo` pasó a ser un valor cerrado con los 7 documentos de acuerdo (alcance, actas, procedimiento, catálogo y maestro de productos), calculado de los metadatos de los documentos; quedan afuera los tickets, el historial y los documentos internos. El modelo ve la lista en el esquema y el servidor rechaza cualquier otro valor. En el grafo, antes de pedir aprobación se validan los argumentos contra el esquema, para que nadie apruebe una llamada que el servidor va a rechazar. Se agregaron 5 pruebas.
- **Resultado medido (dos corridas del caso 4601):** en las dos el respaldo propuesto fue un documento de acuerdo (el alcance, con la cita de `REP-COB-07`). En las dos el agente igual propuso retrabajo aunque había visto el antecedente 4490: la regla garantiza que el respaldo sea válido, no que la decisión sea la correcta. Esa decisión queda para la persona que aprueba.

## Errores del asistente detectados y corregidos

### 1. Temperatura que el modelo ignora
- **Qué hizo mal el asistente:** configuró `temperature=0` en `gemini-3.5-flash-lite` dando por hecho que se aplicaba, como en la PE2. Ese modelo tiene parámetros de muestreo fijos.
- **Cómo lo detecté:** en la primera corrida real el conector avisó: *"Model 'gemini-3.5-flash-lite' uses fixed sampling defaults; the sampling parameter(s) temperature will be ignored."*
- **Cómo lo corregí:** se sacó el parámetro (`src/agente/grafo.py`). Las corridas no son 100 % repetibles, así que las trazas guardadas en `resultados/` son las de referencia.

### 2. Formato de respuesta de FastMCP supuesto
- **Qué hizo mal el asistente:** en la prueba de las herramientas MCP supuso un formato de `FastMCP.call_tool` que no es el de la versión instalada: un dict vuelve como bloques de texto y una lista como una tupla con el contenido estructurado.
- **Cómo lo detecté:** falló `test_llamar_herramientas_del_servidor` con `TypeError: list indices must be integers`.
- **Cómo lo corregí:** se inspeccionó la respuesta real y se corrigió el ayudante de la prueba (`tests/test_mcp_sistema.py`).

### 3. Error de la API del modelo sin capturar
- **Qué hizo mal el asistente:** el nodo `decidir` no capturaba los errores de la API: un error intermitente de Gemini cortó la corrida de los ejemplos en la conversación 3.
- **Cómo lo detecté:** `python -m src.agente.ejemplos` terminó con una excepción dentro de `decidir`.
- **Cómo lo corregí:** `decidir` captura el error y el grafo cierra con `cierre = error_modelo`, un mensaje claro y sin ejecutar nada pendiente. Se agregó una prueba.

### 4. Lista de escrituras fija en el grafo
- **Qué hizo mal el asistente:** marcó la herramienta de escritura con una lista de nombres dentro del grafo (`{"registrar_clasificacion"}`). Una herramienta de escritura nueva en el servidor MCP se habría ejecutado sin pedir aprobación.
- **Cómo lo detecté:** al comparar con el repositorio de ejemplo de la cátedra, que toma la regla de las anotaciones MCP.
- **Cómo lo corregí:** toda herramienta sin `readOnlyHint=True` se trata como escritura (`es_escritura` en `src/agente/herramientas.py`). Se agregó una prueba con una herramienta nueva sin marca, que pausa el grafo en vez de ejecutarse.
