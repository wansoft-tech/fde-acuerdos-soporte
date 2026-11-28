# fde-acuerdos-soporte

Asistente para las consultas de soporte que dependen de lo acordado con el cliente ("esto no funciona como acordamos", "¿esto entraba en el alcance?"). Trabajo del curso Forward Deployed Engineer de Coderhouse, de Tomás Berrotaran. Caso: Wansoft, partner de Odoo, con el cliente ficticio Distribuidora Las Acequias (`LAQ`). Todos los datos son ficticios.

El repositorio crece en cada preentrega; cada una queda marcada con una etiqueta (`pe2`, `pe3`…).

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
