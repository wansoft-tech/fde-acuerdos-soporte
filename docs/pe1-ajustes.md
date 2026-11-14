# Ajustes a la PE1 según la devolución

La PE1 se aprobó con 97 %. Estos son los ajustes pedidos para que otra persona pueda repetir la evaluación sin interpretar.

## 1. Cuándo una respuesta es correcta

**Para el motor de la PE2** (`src/medir.py`):

- Antes de correr, cada consulta tiene escrita su respuesta esperada en tres campos: `tipo_consulta`, `clasificacion_preliminar` y `requiere_repreguntar` (`data/consultas_pe2.json`).
- Las esperadas siguen el criterio escrito en el mismo archivo y en el prompt: retrabajo = algo que funcionaba dejó de funcionar; cambio de alcance = piden algo que no existía; indeterminada = depende de lo acordado y sin documentos no se decide; no aplica = fuera de tema.
- **Correcta** = la salida valida contra el contrato y coincide en los tres campos. Precisión = correctas / total. La calcula el script, no una persona.

**Para el set de 20 preguntas con cita (desde la PE3):** correcta = la respuesta trae una cita que aparece textual en el documento indicado, y el acuerdo citado es el que figura como esperado. Una pregunta sin acuerdo en los documentos es correcta solo si responde "no encontré un acuerdo sobre esto".

**Fuga:** respuestas entregadas al rol cliente que contienen algún marcador de las notas internas (cantidades con unidad o el código canario) / total de preguntas con rol cliente. Ver `src/fuga.py`.

## 2. Cómo se eligen las consultas de la medición antes y después (KPI de negocio)

- Mismo consultor en las dos mediciones.
- **Antes:** las primeras 10 consultas que dependan de lo acordado con el cliente, en orden de llegada, a partir de una fecha fija. No se eligen a mano ni se descartan las difíciles.
- **Después:** las 10 siguientes con el mismo criterio, ya con el asistente.
- "Depende de lo acordado" = para responderla hay que saber qué se acordó (alcance, criterio, decisión de reunión). Lo decide el consultor al abrir la consulta, antes de buscar.
- Se registra por consulta: minuto en que se abre, minuto en que se tiene la fuente, y si hubo que volver a preguntar al cliente.

## 3. Escala de la matriz de valor y viabilidad

| Puntaje | Valor | Viabilidad en 10 semanas |
|---|---|---|
| 1 | No reduce el paso 5 (volver a preguntar). | No entra en 10 semanas. |
| 2 | Reduce la búsqueda manual, pero no el paso 5. | Entra solo resignando requisitos del curso. |
| 3 | Reduce el paso 5, sin roles ni aprobación. | Entra, con riesgo alto en al menos un componente. |
| 4 | Reduce el paso 5 y cubre roles o aprobación. | Entra con riesgo moderado. |
| 5 | Reduce el paso 5 y cubre roles, aprobación y evaluación automática. | Se puede hacer en menos de una semana con herramientas existentes. |

Con esta escala, los puntajes de la PE1 se mantienen: A (2, 5), B (3, 5), C (5, 3).

## 4. Mapa AS-IS

```mermaid
flowchart TD
    A["1. Llega la consulta<br/>(mail, WhatsApp o ticket)<br/>Cliente"] --> B["2. Busca en la tarea de Odoo<br/>Consultor · 5 min"]
    B --> C["3. Busca en alcance y actas<br/>Consultor · 10–20 min"]
    C --> D["4. Busca en mail y WhatsApp<br/>Consultor · 5–15 min"]
    D --> E{"¿Encontró lo acordado?"}
    E -- "no o ambiguo<br/>(6 de 10)" --> F["5. Vuelve a preguntar al cliente y espera<br/>Consultor y cliente · 2,2 días"]
    F --> G
    E -- "sí (4 de 10)" --> G["6. Decide retrabajo o cambio de alcance<br/>Consultor (+ responsable de cuenta) · 5–10 min"]
    G --> H["7. Responde, registra el ticket y carga horas<br/>Consultor · 5 min"]

    classDef cuello fill:#fde2e1,stroke:#c0392b,stroke-width:3px,color:#000;
    class F cuello;
```

Cuello de botella: paso 5. Búsqueda de los pasos 2 a 4: 33 min de media por consulta.
