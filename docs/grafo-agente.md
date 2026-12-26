# Grafo del agente (PE4)

Exportado con `python -m src.agente.grafo --mermaid` (LangGraph `get_graph().draw_mermaid()`). Las flechas punteadas son condicionales.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	decidir(decidir)
	ejecutar_herramienta(ejecutar_herramienta)
	pedir_aprobacion(pedir_aprobacion)
	responder(responder)
	__end__([<p>__end__</p>]):::last
	__start__ --> decidir;
	decidir -.-> ejecutar_herramienta;
	decidir -.-> pedir_aprobacion;
	decidir -.-> responder;
	ejecutar_herramienta --> decidir;
	pedir_aprobacion -.-> ejecutar_herramienta;
	pedir_aprobacion -.-> responder;
	responder --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc

```

| Nodo | Qué hace |
|---|---|
| `decidir` | Llama al modelo con las herramientas del rol. Si el modelo pide una herramienta de escritura, verifica que la cita esté textual en un fragmento recuperado y deja la acción en `pendiente_aprobacion`. Si se llegó a `max_pasos`, no llama al modelo. |
| `ejecutar_herramienta` | Ejecuta las herramientas pedidas (RAG y MCP). Una escritura solo corre si está aprobada, y `aprobado_por` es quien aprobó, no lo que escribió el modelo. Vuelve a `decidir`. |
| `pedir_aprobacion` | `interrupt` con la acción y sus parámetros. El grafo queda guardado en el checkpointer hasta que una persona lo retoma con `Command(resume={"aprobado": ..., "quien": ..., "motivo": ...})`. |
| `responder` | Cierra: deja la respuesta del modelo, o explica el rechazo, el límite de pasos o el error del modelo. |
