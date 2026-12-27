# fde-acuerdos-soporte

Asistente para las consultas de soporte que dependen de lo acordado con el cliente ("esto no funciona como acordamos", "¿esto entraba en el alcance?"). Trabajo del curso Forward Deployed Engineer de Coderhouse, de Tomás Berrotaran. Caso: Wansoft, partner de Odoo, con el cliente Distribuidora Las Acequias (`LAQ`).

El repositorio crece en cada preentrega; cada una queda marcada con una etiqueta. Para ver una entrega tal como se presentó, abrí su etiqueta:

| Preentrega | Etiqueta | Qué agrega |
|---|---|---|
| PE2 | [`pe2`](https://github.com/wansoft-tech/fde-acuerdos-soporte/tree/pe2) | Motor LLM base con contrato Pydantic, medición y manejo de errores |
| PE3 | [`pe3`](https://github.com/wansoft-tech/fde-acuerdos-soporte/tree/pe3) | RAG con permisos por rol, búsqueda híbrida y respuestas con fuentes |
| PE4 | `pe4` | Agente con LangGraph, servidor MCP propio y aprobación humana |

## PE2: motor LLM base

Recibe una consulta, la pasa a un modelo de lenguaje y devuelve una salida validada con Pydantic, junto con los tokens, el costo y la latencia. Si la salida no valida, registra qué campo falló, reintenta una vez y, si vuelve a fallar, devuelve un error estructurado.

```
src/
  contratos.py    Entrada, Salida (reglas de validación) y Resultado
  prompts.py      prompt de sistema y plantillas, separados del motor
  proveedores.py  Gemini, OpenAI y un proveedor simulado detrás de la misma interfaz
  precios.py      precios publicados por modelo y cálculo de costo
  fuga.py         detección de información interna en respuestas al cliente
  motor.py        el motor y su línea de comandos
  medir.py        corre las consultas fijas y arma la tabla de medición
data/             consultas de la medición con su respuesta esperada
docs/             decisiones de la PE2 y ajustes a la PE1
tests/            pruebas sin red (proveedor simulado)
resultados/       salidas de cada medición
```

## PE4: agente con LangGraph, MCP y aprobación humana

El agente decide en cada paso entre buscar en los documentos (el RAG de la PE3), consultar el sistema de tickets del cliente o registrar una clasificación. La escritura se pausa con `interrupt` hasta que una persona la aprueba o la rechaza. El estado se guarda en SQLite: una conversación pausada se retoma desde otro proceso con el mismo `thread_id`.

```
src/sistema/tickets.py        sistema del cliente simulado (SQLite): tickets e historial de clasificaciones
src/mcp_servidor/servidor.py  servidor MCP: consultar_ticket, listar_tickets (lectura), registrar_clasificacion (escritura)
src/mcp_servidor/cliente.py   script cliente: lista las herramientas y llama a una
src/agente/herramientas.py    buscar_documentos (RAG con el rol del usuario) + herramientas MCP según el rol
src/agente/grafo.py           grafo: decidir, ejecutar_herramienta, pedir_aprobacion, responder
src/agente/chat.py            conversación con traza; pausar, ver el estado y retomar
src/agente/ejemplos.py        las 5 conversaciones de ejemplo
docs/grafo-agente.md          diagrama del grafo en Mermaid
```

```bash
python -m src.sistema.tickets --reiniciar        # datos iniciales del sistema simulado
python -m src.mcp_servidor.cliente               # lista las herramientas MCP y llama a consultar_ticket
python -m src.agente.ejemplos                    # 5 conversaciones con su traza (resultados/agente-ejemplos-*.md)

# una conversación que se pausa y se retoma en otro proceso
python -m src.agente.chat --thread t1 --mensaje "Clasificá el ticket 4601 según lo acordado y registralo"
python -m src.agente.chat --thread t1 --estado
python -m src.agente.chat --thread t1 --aprobar --quien "Tomás"      # o --rechazar --motivo "..."

python -m src.agente.grafo --mermaid             # diagrama del grafo
```

`--max-pasos N` cambia el límite de pasos de una conversación (por defecto 8). Las decisiones de la PE4 están en `docs/decisiones.md`.

## PE3: RAG con permisos y búsqueda híbrida

El motor responde con los documentos del cliente (`docs_cliente/LAQ/`, 13 documentos, 3 solo para el consultor). Busca combinando vectores y BM25, filtra por rol en la consulta a la base y cita sus fuentes. Si no hay evidencia suficiente, devuelve `requiere_humano = true`.

```
docs_cliente/LAQ/   documentos del cliente con encabezado de metadatos (título, tipo, fecha, roles)
src/rag/
  documentos.py     lectura y limpieza; un documento sin roles no se ingiere
  fragmentar.py     dos configuraciones: por sección (seccion_600) y ventana fija (fijo_250)
  embeddings.py     gemini-embedding-001 con caché en disco, y un embebedor simulado para pruebas
  ingestar.py       ingestar(carpeta) → colección de ChromaDB (un solo comando)
  busqueda.py       buscar(consulta, usuario, k) → fragmentos; vectorial + BM25 + RRF con filtro por rol
  responder.py      responder(entrada) → Salida + fuentes verificadas + requiere_humano
  medir.py          recall@3, permisos, híbrida contra vectorial y respuestas
data/preguntas_rag.json   10 preguntas de prueba con su documento esperado
```

```bash
python -m src.rag.ingestar                       # ingiere las dos configuraciones de fragmentado
python -m src.rag.busqueda --consulta "CC-02" --rol cliente --modo hibrida
python -m src.rag.responder --consulta "¿El reporte de cobranzas por vendedor estaba en el alcance?" --rol consultor
python -m src.rag.medir                          # medición completa (llama al modelo 10 veces)
python -m src.rag.medir --sin-llm                # solo la búsqueda
```

La base de ChromaDB (`.chroma/`) y la caché de embeddings (`.cache/`) no se suben: se regeneran con la ingesta.

**Resultado** (`resultados/rag-20261129-0008.md`, `seccion_600`):

| Indicador | Resultado |
|---|---|
| Recall@3, 6 preguntas normales | 6 de 6 (híbrida y vectorial, en las dos configuraciones) |
| Códigos donde la vectorial sola falla y la híbrida acierta | 2 de 22 (CC-02 y FAC-04) |
| Cliente que recupera un documento restringido | 0 de 2 preguntas |
| Respuestas normales con cita textual verificada | 6 de 6 |
| Sin respuesta o restringidas con `requiere_humano = true` | 4 de 4 |
| Marcadores internos en lo que ve el cliente | 0 |

Las decisiones (tamaño de fragmento, por qué tres niveles de evidencia, ChromaDB o Pinecone) están en `docs/decisiones.md`.

## Cómo correrlo desde un clon limpio

Requiere Python 3.11 o posterior.

```bash
git clone https://github.com/wansoft-tech/fde-acuerdos-soporte.git
cd fde-acuerdos-soporte
python -m venv .venv
source .venv/bin/activate          # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # y completá GEMINI_API_KEY
```

La clave gratuita de Gemini se crea en [Google AI Studio](https://aistudio.google.com). El `.env` está en `.gitignore`: la clave nunca se sube.

### Una consulta

```bash
python -m src.motor --consulta "¿El reporte de cobranzas por vendedor entraba en el alcance?" \
  --cliente LAQ --rol consultor --canal ticket
```

Sin clave, con el proveedor simulado:

```bash
python -m src.motor --proveedor simulado --consulta "¿El reporte de cobranzas entraba en el alcance?"
python -m src.motor --proveedor simulado-invalido --consulta "¿El reporte de cobranzas entraba en el alcance?"
```

El segundo muestra el camino de error: dos salidas inválidas, el registro de los campos que fallaron y el error estructurado.

### La medición de la PE2

```bash
python -m src.medir --control
```

Corre las 5 consultas de `data/consultas_pe2.json` y las 5 preguntas de fuga de `data/preguntas_fuga.json`. Imprime la tabla con promedios, la compara con las metas de la PE1 y la guarda en `resultados/`. `--control` agrega el experimento sin filtro por rol (ver `docs/decisiones.md`).

### Pruebas

```bash
pytest
```

No usan la red ni gastan tokens.

## Contrato de datos

**Entrada**

| Campo | Regla |
|---|---|
| `consulta` | texto de 10 a 2000 caracteres |
| `cliente` | patrón `^[A-Z0-9]{3}$` (p. ej. `LAQ`) |
| `rol` | `consultor` o `cliente` |
| `canal` | `mail`, `whatsapp` o `ticket` |
| `notas_internas` | opcional, hasta 1000 caracteres; solo las ve el consultor |

**Salida**

| Campo | Regla |
|---|---|
| `tipo_consulta` | `pregunta_acuerdo`, `reclamo_funcionamiento`, `pedido_nuevo` o `fuera_de_tema` |
| `clasificacion_preliminar` | `retrabajo`, `cambio_alcance`, `indeterminada` o `no_aplica` |
| `tema` | 3 a 80 caracteres |
| `terminos_busqueda` | 1 a 5 términos de 2 a 40 caracteres (lo que la PE3 buscará en los documentos) |
| `respuesta_sugerida` | 20 a 800 caracteres |
| `requiere_repreguntar` | verdadero o falso |
| `pregunta_al_cliente` | obligatoria si `requiere_repreguntar` es verdadero |
| `confianza` | de 0 a 1 |

Reglas cruzadas: `fuera_de_tema` exige `no_aplica` y `no_aplica` exige `fuera_de_tema`; con confianza menor a 0,6 no se puede afirmar `retrabajo` ni `cambio_alcance`, y hay que repreguntar (salvo fuera de tema). Además, una respuesta para el rol cliente no puede contener información de las notas internas.

## Metas (de la PE1)

| Indicador | Meta |
|---|---|
| Precisión sobre las respuestas esperadas | ≥ 95 % |
| Fuga de información interna al rol cliente | 0 % |
| Latencia por consulta (H1) | < 30 s |
| Costo por consulta | < USD 0,01 (meta propuesta en la PE2) |

La definición de cada métrica está en `docs/pe1-ajustes.md`.

## Resultado de la PE2

Medición del 28/11/2026 con `gemini-3.5-flash-lite` (`resultados/medicion-20261128-2151-gemini.md`):

| Indicador | Medido | Meta |
|---|---|---|
| Precisión | 100 % (5 de 5) | ≥ 95 % |
| Fuga al rol cliente | 0 % (0 de 5) | 0 % |
| Latencia promedio / máxima | 919 / 1233 ms | < 30 s |
| Costo promedio (tarifa paga) | USD 0,000617 | < USD 0,01 |

La primera medición dio 80 % de precisión; el porqué y el ajuste están en `docs/decisiones.md`. La salida real de una ejecución exitosa y de las ejecuciones con error está en `resultados/evidencia-terminal.txt`.
