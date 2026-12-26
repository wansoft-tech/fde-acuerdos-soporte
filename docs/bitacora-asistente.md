# Bitácora del asistente de código (PE4)

El servidor MCP, el agente y las pruebas se construyeron con Claude Code como asistente de código, trabajando sobre este repositorio.

## Prompts usados para construir el servidor MCP

1. **Pedido inicial (Tomás).** La consigna completa de la PE4 pegada en el chat: agente en LangGraph con estado `mensajes`, `usuario`, `pasos` y `pendiente_aprobacion`; servidor MCP propio con al menos 2 herramientas tipadas, una de lectura y una de escritura; sistema del cliente simulado en SQLite; script cliente que liste y llame a las herramientas; descripciones claras para que el modelo elija bien.
2. _(pendiente de completar por Tomás)_
3. _(pendiente de completar por Tomás)_

## Errores del asistente detectados y corregidos

| # | Qué hizo mal el asistente | Cómo se detectó | Corrección |
|---|---|---|---|
| 1 | Configuró `temperature=0` en `gemini-3.5-flash-lite` dando por hecho que se aplicaba, como en la PE2. Ese modelo tiene parámetros de muestreo fijos y la ignora. | Aviso del conector en la primera corrida real: *"Model 'gemini-3.5-flash-lite' uses fixed sampling defaults; the sampling parameter(s) temperature will be ignored."* | Se sacó el parámetro (`src/agente/grafo.py`). Las corridas no son 100 % repetibles; por eso las trazas guardadas en `resultados/` son las de referencia. |
| 2 | En la prueba de las herramientas MCP supuso un formato de respuesta de `FastMCP.call_tool` que no es el de la versión instalada (un dict devuelve bloques de texto; una lista, una tupla con el contenido estructurado). | Falló `test_llamar_herramientas_del_servidor` con `TypeError: list indices must be integers`. | Se inspeccionó la respuesta real y se corrigió el ayudante de la prueba (`tests/test_mcp_sistema.py`). |
| 3 | El nodo `decidir` no capturaba los errores de la API del modelo: un error intermitente de Gemini cortó la corrida de los ejemplos en la conversación 3. | La corrida de `src.agente.ejemplos` terminó con una excepción dentro de `decidir`. | `decidir` captura el error y el grafo cierra con `cierre = error_modelo`, un mensaje claro y sin ejecutar nada pendiente. Se agregó una prueba. |
| 4 | Pasaba al modelo el resultado de `listar_tickets` como una lista de textos JSON escapados (el adaptador MCP devuelve un bloque de texto por ticket). | Se vio en la traza de la conversación 2. | Los bloques de texto se convierten a JSON antes de pasarlos al modelo (`_a_json` en `src/agente/grafo.py`). |
