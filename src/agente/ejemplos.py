"""Las 5 conversaciones de ejemplo de la PE4, con su traza de pasos.

Corre contra Gemini, el RAG y el servidor MCP reales. La decisión humana la toma este script al
retomar el grafo (Command(resume=...)), igual que la tomaría una persona desde src.agente.chat.

Uso:
    python -m src.agente.ejemplos
"""

import asyncio
import io
import logging
import sys
import time
from datetime import datetime

from langgraph.types import Command

from src.agente.chat import correr, imprimir_final
from src.agente.grafo import estado_inicial
from src.sistema import tickets
from src.sistema.tickets import RAIZ

CONSULTOR = {"nombre": "Tomás", "rol": "consultor", "cliente": "LAQ"}
RUTA_ESTADO = RAIZ / ".estado" / "ejemplos.sqlite"

CONVERSACIONES = [
    {"id": "1-consulta-documentos", "tipo": "solo consulta",
     "mensaje": "¿El reporte de cobranzas por vendedor estaba incluido en el alcance de la implementación?"},
    {"id": "2-consulta-sistema", "tipo": "solo consulta",
     "mensaje": "¿En qué estado está el ticket 4604 y qué tickets abiertos quedan sin clasificar?"},
    {"id": "3-accion-aprobada", "tipo": "acción aprobada",
     "mensaje": "Clasificá el ticket 4602 según lo acordado con el cliente y registralo en el sistema.",
     "decision": {"aprobado": True, "quien": "Tomás"}},
    {"id": "4-accion-rechazada", "tipo": "acción rechazada",
     "mensaje": "Clasificá el ticket 4603 según lo acordado con el cliente y registralo en el sistema.",
     "decision": {"aprobado": False, "quien": "Tomás",
                  "motivo": "prefiero confirmarlo con el responsable de cuenta antes de registrarlo"}},
    {"id": "5-limite-de-pasos", "tipo": "llega al límite de pasos", "max_pasos": 2,
     "mensaje": "Revisá todos los tickets abiertos, buscá en los documentos el respaldo de cada uno y clasificalos."},
]


async def una_conversacion(c: dict, salida) -> dict:
    thread = f"ejemplo-{c['id']}"
    print(f"\n### {c['id']} ({c['tipo']})\n", file=salida)
    print(f"thread_id={thread}" + (f", max_pasos={c['max_pasos']}" if c.get("max_pasos") else ""), file=salida)
    print(f"Tomás (consultor): {c['mensaje']}\n```", file=salida)
    resultado = await correr(thread, estado_inicial(c["mensaje"], CONSULTOR), CONSULTOR, c.get("max_pasos"),
                             salida, RUTA_ESTADO)
    if resultado["interrupciones"]:
        imprimir_final(resultado, salida)
        if "decision" not in c:
            print("(el agente pidió una aprobación que este ejemplo no esperaba)", file=salida)
            print("```", file=salida)
            return resultado
        d = c["decision"]
        print(f"\n[persona] {d['quien']} {'APRUEBA' if d['aprobado'] else 'RECHAZA'}"
              + (f": {d['motivo']}" if d.get("motivo") else ""), file=salida)
        resultado = await correr(thread, Command(resume=d), None, c.get("max_pasos"), salida, RUTA_ESTADO)
    elif "decision" in c:
        print("(el agente no llegó a pedir aprobación)", file=salida)
    imprimir_final(resultado, salida)
    print("```", file=salida)
    return resultado


class Doble(io.TextIOBase):
    def __init__(self, *destinos):
        self.destinos = destinos

    def write(self, s):
        for d in self.destinos:
            d.write(s)
        return len(s)


async def main_async() -> str:
    tickets.reiniciar()
    if RUTA_ESTADO.exists():
        RUTA_ESTADO.unlink()
    buffer = io.StringIO()
    salida = Doble(sys.stdout, buffer)
    print(f"# Conversaciones de ejemplo del agente — {datetime.now():%d/%m/%Y %H:%M}", file=salida)
    resumen = []
    for i, c in enumerate(CONVERSACIONES):
        r = await una_conversacion(c, salida)
        v = r["valores"]
        resumen.append((c["id"], c["tipo"], v.get("pasos"), v.get("cierre")))
        if i < len(CONVERSACIONES) - 1:
            time.sleep(2)
    print("\n### Resumen\n\n| Conversación | Tipo | Pasos | Cierre |\n|---|---|---|---|", file=salida)
    for fila in resumen:
        print("| " + " | ".join(str(x) for x in fila) + " |", file=salida)
    print("\n### Sistema del cliente después de los ejemplos\n\n```", file=salida)
    for t in tickets.listar_tickets("todos"):
        print(f"{t['numero']}  {t['estado']:<9} {t['clasificacion']:<15} {t['titulo']}", file=salida)
    print("```", file=salida)
    return buffer.getvalue()


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.WARNING)
    for ruidoso in ("google_genai", "httpx", "httpx2", "chromadb", "mcp", "langchain_google_genai"):
        logging.getLogger(ruidoso).setLevel(logging.ERROR)
    texto = asyncio.run(main_async())
    destino = RAIZ / "resultados" / f"agente-ejemplos-{datetime.now():%Y%m%d-%H%M}.md"
    destino.write_text(texto, encoding="utf-8")
    print(f"\nGuardado en resultados/{destino.name}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
