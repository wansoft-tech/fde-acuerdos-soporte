# fde-acuerdos-soporte

Repositorio del curso Forward Deployed Engineer (Coderhouse) de Tomás Berrotaran. Un solo repositorio que crece en cada preentrega; al cerrar cada una se marca con una etiqueta (`git tag pe2`, `pe3`…).

- Caso: consultas de soporte de Wansoft que dependen de lo acordado con el cliente. Cliente: Distribuidora Las Acequias (`LAQ`). No se suben datos reales de clientes.
- Metas de la PE1: precisión ≥ 95 %, 0 % de fuga de información interna al rol cliente, respuesta en menos de 30 s. Las definiciones están en `docs/pe1-ajustes.md`; no se cambian sin dejarlo escrito.
- Decisiones y trade-offs: `docs/decisiones.md`. Una decisión nueva se agrega ahí.
- Documentos, mensajes del motor y commits en español rioplatense.
- Las mediciones salen de ejecuciones reales (`python -m src.medir`). Nunca se completa una tabla con valores estimados.
- La clave de la API va en `.env` o en el entorno, nunca en el repositorio ni en el chat.
- Antes de commitear: `pytest`.
