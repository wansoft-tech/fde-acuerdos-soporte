"""Conversación con el agente, con traza de pasos y estado persistente en SQLite.

Uso:
    python -m src.agente.chat --thread t1 --mensaje "¿El reporte de cobranzas por vendedor estaba en el alcance?"
    python -m src.agente.chat --thread t2 --mensaje "Clasificá el ticket 4602 y registralo"   # se pausa
    python -m src.agente.chat --thread t2 --estado                                            # qué espera
    python -m src.agente.chat --thread t2 --aprobar --quien "Tomás"                           # retoma
    python -m src.agente.chat --thread t2 --rechazar --quien "Tomás" --motivo "..."           # retoma

Si el grafo queda esperando una aprobación, el proceso termina y el estado queda guardado en
.estado/checkpoints.sqlite. Otro proceso lo retoma con el mismo --thread.
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from src.agente.grafo import construir_grafo, estado_inicial
from src.agente.herramientas import crear_herramientas
from src.contratos import Usuario
from src.sistema.tickets import RAIZ

RUTA_ESTADO = RAIZ / ".estado" / "checkpoints.sqlite"


def _corto(texto: str, n: int = 160) -> str:
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= n else texto[: n - 3] + "..."


def _resumen_resultado(msg: ToolMessage) -> str:
    try:
        datos = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
    except json.JSONDecodeError:
        return _corto(msg.content)
    if msg.name == "buscar_documentos" and isinstance(datos, list):
        return f"{len(datos)} fragmentos: " + ", ".join(d["fragmento_id"] for d in datos)
    if isinstance(datos, str):
        try:
            datos = json.loads(datos)
        except json.JSONDecodeError:
            return _corto(datos)
    return _corto(json.dumps(datos, ensure_ascii=False))


def imprimir_actualizacion(nodo: str, cambios: dict | tuple, salida) -> None:
    if nodo == "__interrupt__":
        for intr in cambios:
            v = intr.value
            print(f"  ⏸  pedir_aprobacion: se pausa y espera a una persona → {v['accion']}"
                  f"({json.dumps(v['parametros'], ensure_ascii=False)})", file=salida)
        return
    cambios = cambios or {}
    if nodo == "decidir":
        if cambios.get("cierre") == "limite":
            print("  •  decidir: se alcanzó el máximo de pasos", file=salida)
            return
        for m in cambios.get("mensajes", []):
            paso = cambios.get("pasos")
            if isinstance(m, AIMessage) and m.tool_calls:
                for tc in m.tool_calls:
                    marca = "  [ESCRITURA: requiere aprobación]" if cambios.get("pendiente_aprobacion") and \
                        cambios["pendiente_aprobacion"]["tool_call_id"] == tc["id"] else ""
                    print(f"  {paso}. decidir → {tc['name']}({_corto(json.dumps(tc['args'], ensure_ascii=False), 200)})"
                          f"{marca}", file=salida)
            elif isinstance(m, AIMessage):
                print(f"  {paso}. decidir → responder (sin más herramientas)", file=salida)
    elif nodo == "ejecutar_herramienta":
        for m in cambios.get("mensajes", []):
            print(f"     ejecutar_herramienta: {m.name} → {_resumen_resultado(m)}", file=salida)
    elif nodo == "pedir_aprobacion":
        p = cambios.get("pendiente_aprobacion")
        if p and p.get("aprobado"):
            print(f"  ▶  pedir_aprobacion: APROBADA por {p['aprobado_por']}", file=salida)
        elif cambios.get("rechazo"):
            r = cambios["rechazo"]
            print(f"  ▶  pedir_aprobacion: RECHAZADA por {r['quien']} ({r['motivo']})", file=salida)
    elif nodo == "responder":
        print("     responder", file=salida)


async def correr(thread: str, entrada, usuario: dict | None, max_pasos: int | None, salida=sys.stdout,
                 ruta_estado: Path = RUTA_ESTADO, herramientas=None, modelo=None) -> dict:
    """Corre el grafo hasta terminar o hasta que pida aprobación. Devuelve el estado final del thread."""
    ruta_estado.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(ruta_estado)) as checkpointer:
        config = {"configurable": {"thread_id": thread}}
        if max_pasos:
            config["configurable"]["max_pasos"] = max_pasos
        if usuario is None:  # retomar: el usuario sale del estado guardado
            previo = await _grafo_para_leer(checkpointer).aget_state(config)
            usuario = previo.values["usuario"]
        herramientas = herramientas if herramientas is not None else await crear_herramientas(Usuario(**usuario))
        grafo = construir_grafo(herramientas, modelo=modelo, checkpointer=checkpointer)
        async for actualizacion in grafo.astream(entrada, config, stream_mode="updates"):
            for nodo, cambios in actualizacion.items():
                imprimir_actualizacion(nodo, cambios, salida)
        estado = await grafo.aget_state(config)
        return {"valores": estado.values, "siguiente": estado.next, "interrupciones": [i.value for i in estado.interrupts]}


def _grafo_para_leer(checkpointer):
    class _ModeloNulo:
        def bind_tools(self, _):
            return self

    return construir_grafo([], modelo=_ModeloNulo(), checkpointer=checkpointer)


async def ver_estado(thread: str, ruta_estado: Path = RUTA_ESTADO) -> dict:
    async with AsyncSqliteSaver.from_conn_string(str(ruta_estado)) as checkpointer:
        estado = await _grafo_para_leer(checkpointer).aget_state({"configurable": {"thread_id": thread}})
        v = estado.values
        return {"thread_id": thread, "usuario": v.get("usuario"), "pasos": v.get("pasos"),
                "mensajes": len(v.get("mensajes", [])), "pendiente_aprobacion": v.get("pendiente_aprobacion"),
                "siguiente_nodo": list(estado.next)}


def imprimir_final(resultado: dict, salida=sys.stdout) -> None:
    if resultado["interrupciones"]:
        i = resultado["interrupciones"][0]
        print(f"\nEsperando aprobación: {i['pregunta']}", file=salida)
        print(json.dumps(i["parametros"], ensure_ascii=False, indent=2), file=salida)
        return
    ultimo = resultado["valores"]["mensajes"][-1]
    print(f"\nRespuesta ({resultado['valores'].get('cierre')}, {resultado['valores'].get('pasos')} pasos):", file=salida)
    print(ultimo.text if hasattr(ultimo, "text") else ultimo.content, file=salida)


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.WARNING)
    for ruidoso in ("google_genai", "httpx", "httpx2", "chromadb", "mcp", "langchain_google_genai"):
        logging.getLogger(ruidoso).setLevel(logging.ERROR)
    p = argparse.ArgumentParser(description="Conversación con el agente supervisado.")
    p.add_argument("--thread", required=True)
    p.add_argument("--mensaje")
    p.add_argument("--nombre", default="Tomás")
    p.add_argument("--rol", default="consultor", choices=["consultor", "cliente"])
    p.add_argument("--max-pasos", type=int, default=None)
    p.add_argument("--aprobar", action="store_true")
    p.add_argument("--rechazar", action="store_true")
    p.add_argument("--quien", default="Tomás")
    p.add_argument("--motivo", default="")
    p.add_argument("--estado", action="store_true", help="Muestra lo que quedó guardado en el thread.")
    a = p.parse_args(argv)

    if a.estado:
        print(json.dumps(asyncio.run(ver_estado(a.thread)), ensure_ascii=False, indent=2, default=str))
        return 0
    if a.aprobar or a.rechazar:
        entrada, usuario = Command(resume={"aprobado": a.aprobar, "quien": a.quien, "motivo": a.motivo}), None
        print(f"[{a.thread}] retoma con la decisión: {'aprobar' if a.aprobar else 'rechazar'} ({a.quien})")
    elif a.mensaje:
        usuario = {"nombre": a.nombre, "rol": a.rol, "cliente": "LAQ"}
        entrada = estado_inicial(a.mensaje, usuario)
        print(f"[{a.thread}] {a.nombre} ({a.rol}): {a.mensaje}")
    else:
        p.error("Falta --mensaje, --aprobar, --rechazar o --estado.")
    resultado = asyncio.run(correr(a.thread, entrada, usuario, a.max_pasos))
    imprimir_final(resultado)
    return 0


if __name__ == "__main__":
    sys.exit(main())
