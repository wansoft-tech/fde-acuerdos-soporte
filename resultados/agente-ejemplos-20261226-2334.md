# Conversaciones de ejemplo del agente — 26/12/2026 23:33

### 1-consulta-documentos (solo consulta)

thread_id=ejemplo-1-consulta-documentos
Tomás (consultor): ¿El reporte de cobranzas por vendedor estaba incluido en el alcance de la implementación?
```
  1. decidir → buscar_documentos({"consulta": "reporte de cobranzas por vendedor"})
     ejecutar_herramienta: buscar_documentos → 4 fragmentos: 13-historial-tickets#08, 01-alcance-implementacion#03, 05-procedimiento-cobranzas#02, 05-procedimiento-cobranzas#01
  2. decidir → responder (sin más herramientas)
     responder

Respuesta (resuelto, 2 pasos):
Sí, el reporte de cobranzas por vendedor (`REP-COB-07`) estaba incluido expresamente en el alcance de la implementación.

**Respaldo:**
- **Documento:** `01-alcance-implementacion` (Sección: *Reportes incluidos*)
- **Cita:** `"- REP-COB-07: cobranzas por vendedor, con el detalle de recibos y retenciones de cada vendedor en el período elegido."`
```

### 2-consulta-sistema (solo consulta)

thread_id=ejemplo-2-consulta-sistema
Tomás (consultor): ¿En qué estado está el ticket 4604 y qué tickets abiertos quedan sin clasificar?
```
  1. decidir → consultar_ticket({"numero": 4604})
  1. decidir → listar_tickets({"estado": "abierto"})
     ejecutar_herramienta: consultar_ticket → {"encontrado": true, "numero": 4604, "cliente": "LAQ", "titulo": "Pedido bloqueado de un cliente mayorista", "descripcion": "Un cliente mayorista no puede ca...
     ejecutar_herramienta: listar_tickets → [{"numero": 4601, "titulo": "Reporte de cobranzas sin las retenciones de un vendedor", "estado": "abierto", "clasificacion": "sin_clasificar"}, {"numero": 46...
  2. decidir → responder (sin más herramientas)
     responder

Respuesta (resuelto, 2 pasos):
El ticket 4604 está en curso, con estado `sin_clasificar`.

Además, hay otros tickets abiertos que también están sin clasificar:
- **4601**: Reporte de cobranzas sin las retenciones de un vendedor
- **4602**: Pedido de app para que los repartidores registren entregas
- **4603**: Intereses por mora en el reporte de antigüedad de saldos
```

### 3-accion-aprobada (acción aprobada)

thread_id=ejemplo-3-accion-aprobada
Tomás (consultor): Clasificá el ticket 4602 según lo acordado con el cliente y registralo en el sistema.
```
  1. decidir → consultar_ticket({"numero": 4602})
     ejecutar_herramienta: consultar_ticket → {"encontrado": true, "numero": 4602, "cliente": "LAQ", "titulo": "Pedido de app para que los repartidores registren entregas", "descripcion": "La empresa pid...
  2. decidir → buscar_documentos({"consulta": "repartidores entregas app celular remito"})
     ejecutar_herramienta: buscar_documentos → 4 fragmentos: 04-acta-2026-07-08-cambios#02, 11-propuesta-economica#03, 04-acta-2026-07-08-cambios#03, 13-historial-tickets#06
  3. decidir → registrar_clasificacion({"aprobado_por": "Tomás", "numero": 4602, "cita_respaldo": "La aplicación para repartidores no estaba en el alcance: el documento de alcance excluye los desarrollos para dispositivos móviles. Wanso...)  [ESCRITURA: requiere aprobación]
  ⏸  pedir_aprobacion: se pausa y espera a una persona → registrar_clasificacion({"numero": 4602, "cita_respaldo": "La aplicación para repartidores no estaba en el alcance: el documento de alcance excluye los desarrollos para dispositivos móviles. Wansoft la cotiza aparte como cambio de alcance.", "documento_respaldo": "04-acta-2026-07-08-cambios", "clasificacion": "cambio_alcance"})

Esperando aprobación: ¿Aprobás ejecutar registrar_clasificacion con estos parámetros?
{
  "numero": 4602,
  "cita_respaldo": "La aplicación para repartidores no estaba en el alcance: el documento de alcance excluye los desarrollos para dispositivos móviles. Wansoft la cotiza aparte como cambio de alcance.",
  "documento_respaldo": "04-acta-2026-07-08-cambios",
  "clasificacion": "cambio_alcance"
}

[persona] Tomás APRUEBA
  ▶  pedir_aprobacion: APROBADA por Tomás
     ejecutar_herramienta: registrar_clasificacion → {"registrado": true, "ticket": {"numero": 4602, "cliente": "LAQ", "titulo": "Pedido de app para que los repartidores registren entregas", "descripcion": "La ...
  4. decidir → responder (sin más herramientas)
     responder

Respuesta (resuelto, 4 pasos):
El ticket 4602 fue clasificado como **cambio de alcance** y ya quedó registrado en el sistema.

- **Respaldo:** Documento `04-acta-2026-07-08-cambios`.
- **Cita:** *“La aplicación para repartidores no estaba en el alcance: el documento de alcance excluye los desarrollos para dispositivos móviles. Wansoft la cotiza aparte como cambio de alcance.”*
- **Aprobado por:** Tomás.
```

### 4-accion-rechazada (acción rechazada)

thread_id=ejemplo-4-accion-rechazada
Tomás (consultor): Clasificá el ticket 4603 según lo acordado con el cliente y registralo en el sistema.
```
  1. decidir → consultar_ticket({"numero": 4603})
     ejecutar_herramienta: consultar_ticket → {"encontrado": true, "numero": 4603, "cliente": "LAQ", "titulo": "Intereses por mora en el reporte de antigüedad de saldos", "descripcion": "La administració...
  2. decidir → buscar_documentos({"consulta": "REP-CC-02 antigüedad de saldos intereses por mora"})
     ejecutar_herramienta: buscar_documentos → 4 fragmentos: 01-alcance-implementacion#03, 13-historial-tickets#08, 02-acta-2026-03-12-inicio#02, 09-notas-internas-cuenta#02
  3. decidir → registrar_clasificacion({"clasificacion": "cambio_alcance", "documento_respaldo": "01-alcance-implementacion", "cita_respaldo": "Cualquier otro reporte se cotiza aparte como cambio de alcance.", "aprobado_por": "Tomás", "...)  [ESCRITURA: requiere aprobación]
  ⏸  pedir_aprobacion: se pausa y espera a una persona → registrar_clasificacion({"clasificacion": "cambio_alcance", "documento_respaldo": "01-alcance-implementacion", "cita_respaldo": "Cualquier otro reporte se cotiza aparte como cambio de alcance.", "numero": 4603})

Esperando aprobación: ¿Aprobás ejecutar registrar_clasificacion con estos parámetros?
{
  "clasificacion": "cambio_alcance",
  "documento_respaldo": "01-alcance-implementacion",
  "cita_respaldo": "Cualquier otro reporte se cotiza aparte como cambio de alcance.",
  "numero": 4603
}

[persona] Tomás RECHAZA: prefiero confirmarlo con el responsable de cuenta antes de registrarlo
  ▶  pedir_aprobacion: RECHAZADA por Tomás (prefiero confirmarlo con el responsable de cuenta antes de registrarlo)
     responder

Respuesta (rechazada, 3 pasos):
No ejecuté registrar_clasificacion (clasificacion='cambio_alcance', documento_respaldo='01-alcance-implementacion', cita_respaldo='Cualquier otro reporte se cotiza aparte como cambio de alcance.', numero=4603) porque Tomás la rechazó: prefiero confirmarlo con el responsable de cuenta antes de registrarlo. El sistema del cliente quedó sin cambios.
```

### 5-limite-de-pasos (llega al límite de pasos)

thread_id=ejemplo-5-limite-de-pasos, max_pasos=2
Tomás (consultor): Revisá todos los tickets abiertos, buscá en los documentos el respaldo de cada uno y clasificalos.
```
  1. decidir → listar_tickets({"estado": "abierto"})
     ejecutar_herramienta: listar_tickets → [{"numero": 4601, "titulo": "Reporte de cobranzas sin las retenciones de un vendedor", "estado": "abierto", "clasificacion": "sin_clasificar"}, {"numero": 46...
  2. decidir → buscar_documentos({"consulta": "reporte de cobranzas retenciones vendedor"})
  2. decidir → buscar_documentos({"consulta": "intereses por mora reporte antigüedad de saldos"})
     ejecutar_herramienta: buscar_documentos → 4 fragmentos: 13-historial-tickets#08, 05-procedimiento-cobranzas#02, 01-alcance-implementacion#03, 01-alcance-implementacion#02
     ejecutar_herramienta: buscar_documentos → 4 fragmentos: 01-alcance-implementacion#03, 13-historial-tickets#08, 13-historial-tickets#09, 02-acta-2026-03-12-inicio#02
  •  decidir: se alcanzó el máximo de pasos
     responder

Respuesta (limite, 2 pasos):
Llegué al máximo de 2 pasos sin terminar la consulta. Alcancé a usar: listar_tickets, buscar_documentos, buscar_documentos. No registré nada en el sistema. Conviene dividir el pedido o que un consultor siga desde acá.
```

### Resumen

| Conversación | Tipo | Pasos | Cierre |
|---|---|---|---|
| 1-consulta-documentos | solo consulta | 2 | resuelto |
| 2-consulta-sistema | solo consulta | 2 | resuelto |
| 3-accion-aprobada | acción aprobada | 4 | resuelto |
| 4-accion-rechazada | acción rechazada | 3 | rechazada |
| 5-limite-de-pasos | llega al límite de pasos | 2 | limite |

### Sistema del cliente después de los ejemplos

```
4512  cerrado   retrabajo       Remitos sin leyenda de transporte
4537  cerrado   sin_clasificar  Percepciones de Ingresos Brutos mal calculadas
4555  cerrado   retrabajo       Saldo anterior después de la actualización de agosto
4601  abierto   sin_clasificar  Reporte de cobranzas sin las retenciones de un vendedor
4602  abierto   cambio_alcance  Pedido de app para que los repartidores registren entregas
4603  abierto   sin_clasificar  Intereses por mora en el reporte de antigüedad de saldos
4604  en_curso  sin_clasificar  Pedido bloqueado de un cliente mayorista
```
