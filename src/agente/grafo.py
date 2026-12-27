"""Agente en LangGraph: decide, ejecuta herramientas, pide aprobación antes de escribir y responde.

    START → decidir ─┬─ herramienta de lectura ──→ ejecutar_herramienta → decidir
                     ├─ herramienta de escritura → pedir_aprobacion ─┬─ aprobada → ejecutar_herramienta
                     │                                               └─ rechazada → responder
                     ├─ sin herramientas (ya puede responder) ──→ responder
                     └─ llegó al máximo de pasos ───────────────→ responder → END

Uso:
    python -m src.agente.grafo --mermaid    # exporta el diagrama
"""

import json
import os
import sys
from typing import Annotated, Any, Optional, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt

from src.agente.herramientas import es_escritura
from src.prompts import PROMPT_AGENTE, PROMPT_AGENTE_CLIENTE_EXTRA

MAX_PASOS_POR_DEFECTO = int(os.environ.get("MAX_PASOS", "8"))


class Estado(TypedDict, total=False):
    mensajes: Annotated[list[AnyMessage], add_messages]
    usuario: dict  # {"nombre", "rol", "cliente"}: lo fija la aplicación, no el modelo
    pasos: int  # cuántas veces decidió el modelo en esta consulta
    pendiente_aprobacion: Optional[dict]  # acción de escritura esperando a una persona
    cierre: Optional[str]  # resuelto | rechazada | limite | error_modelo
    rechazo: Optional[dict]
    bloqueo: Optional[str]  # por qué una escritura no llegó a pedir aprobación


def _ultimo_ai(mensajes: list[AnyMessage]) -> AIMessage | None:
    return next((m for m in reversed(mensajes) if isinstance(m, AIMessage)), None)


def crear_modelo():
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(model=os.environ.get("GEMINI_MODELO", "gemini-3.5-flash-lite"),
                                  google_api_key=os.environ.get("GEMINI_API_KEY"), max_retries=2)


def construir_grafo(herramientas: list[BaseTool], modelo=None, checkpointer=None, max_pasos: int | None = None):
    """Arma el grafo. El modelo y las herramientas se inyectan: en las pruebas son simulados."""
    por_nombre = {h.name: h for h in herramientas}
    escrituras = {h.name for h in herramientas if es_escritura(h)}
    modelo_con_herramientas = (modelo or crear_modelo()).bind_tools(herramientas)
    limite = max_pasos or MAX_PASOS_POR_DEFECTO

    async def decidir(estado: Estado, config) -> dict:
        tope = config.get("configurable", {}).get("max_pasos", limite)
        if estado.get("pasos", 0) >= tope:
            return {"cierre": "limite"}
        u = estado["usuario"]
        sistema = PROMPT_AGENTE.format(nombre=u["nombre"], rol=u["rol"])
        if u["rol"] == "cliente":
            sistema += PROMPT_AGENTE_CLIENTE_EXTRA
        try:
            ai = await modelo_con_herramientas.ainvoke([SystemMessage(sistema)] + estado["mensajes"])
        except Exception as exc:  # límite de uso, sin conexión, clave inválida: se cierra con un mensaje claro
            return {"cierre": "error_modelo", "rechazo": {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}}
        cambios: dict[str, Any] = {"mensajes": [ai], "pasos": estado.get("pasos", 0) + 1}
        escritura = [tc for tc in ai.tool_calls if tc["name"] in escrituras]
        cambios["bloqueo"] = None
        if escritura:
            tc = escritura[0]
            # Las escrituras que se apoyan en un documento (las que llevan cita_respaldo) se verifican antes.
            lleva_cita = "cita_respaldo" in (por_nombre[tc["name"]].args if tc["name"] in por_nombre else {})
            problema = validar_argumentos(por_nombre.get(tc["name"]), tc["args"])
            if problema is None and lleva_cita:
                problema = verificar_respaldo(estado["mensajes"], tc["args"])
            if problema:
                # No se molesta a la persona con una acción sin respaldo: el error vuelve al modelo.
                cambios["bloqueo"] = problema
            else:
                # Queda guardado en el estado mientras el grafo espera: se ve al retomar el thread.
                cambios["pendiente_aprobacion"] = {"herramienta": tc["name"], "parametros": tc["args"],
                                                   "tool_call_id": tc["id"]}
        return cambios

    def despues_de_decidir(estado: Estado) -> str:
        if estado.get("cierre") in ("limite", "error_modelo"):
            return "responder"
        ai = _ultimo_ai(estado["mensajes"])
        if ai is None or not ai.tool_calls:
            return "responder"
        return "pedir_aprobacion" if estado.get("pendiente_aprobacion") else "ejecutar_herramienta"

    def pedir_aprobacion(estado: Estado) -> dict:
        pendiente = estado["pendiente_aprobacion"]
        mostrar = {k: v for k, v in pendiente["parametros"].items() if k != "aprobado_por"}
        decision = interrupt({
            "tipo": "aprobacion",
            "accion": pendiente["herramienta"],
            "parametros": mostrar,
            "pregunta": f"¿Aprobás ejecutar {pendiente['herramienta']} con estos parámetros?",
        })
        aprobado = bool(decision.get("aprobado"))
        quien = decision.get("quien") or "sin nombre"
        if aprobado:
            return {"pendiente_aprobacion": {**pendiente, "aprobado": True, "aprobado_por": quien}}
        ai = _ultimo_ai(estado["mensajes"])
        motivo = decision.get("motivo") or "sin motivo"
        rechazos = [ToolMessage(content=json.dumps({"ejecutado": False, "motivo": f"Rechazada por {quien}: {motivo}"},
                                                   ensure_ascii=False), tool_call_id=tc["id"], name=tc["name"])
                    for tc in ai.tool_calls]
        return {"mensajes": rechazos, "pendiente_aprobacion": None, "cierre": "rechazada",
                "rechazo": {"accion": pendiente["herramienta"], "parametros": mostrar, "quien": quien, "motivo": motivo}}

    def despues_de_aprobacion(estado: Estado) -> str:
        return "responder" if estado.get("cierre") == "rechazada" else "ejecutar_herramienta"

    async def ejecutar_herramienta(estado: Estado) -> dict:
        ai = _ultimo_ai(estado["mensajes"])
        pendiente = estado.get("pendiente_aprobacion") or {}
        resultados = []
        for tc in ai.tool_calls:
            args = dict(tc["args"])
            if tc["name"] in escrituras:
                # Defensa adicional: una escritura sin aprobación registrada no se ejecuta nunca.
                if not (pendiente.get("aprobado") and pendiente.get("tool_call_id") == tc["id"]):
                    motivo = estado.get("bloqueo") or "Falta la aprobación de una persona."
                    contenido = json.dumps({"ejecutado": False, "motivo": motivo}, ensure_ascii=False)
                    resultados.append(ToolMessage(content=contenido, tool_call_id=tc["id"], name=tc["name"]))
                    continue
                args["aprobado_por"] = pendiente["aprobado_por"]  # quien aprobó, no lo que escribió el modelo
            herramienta = por_nombre.get(tc["name"])
            if herramienta is None:
                contenido = json.dumps({"error": f"La herramienta {tc['name']} no existe para este usuario."})
            else:
                try:
                    salida = await herramienta.ainvoke(args)
                    contenido = salida if isinstance(salida, str) else json.dumps(_a_json(salida), ensure_ascii=False)
                except Exception as exc:  # el error vuelve al modelo como dato, no corta el grafo
                    contenido = json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)
            resultados.append(ToolMessage(content=contenido, tool_call_id=tc["id"], name=tc["name"]))
        return {"mensajes": resultados, "pendiente_aprobacion": None, "bloqueo": None}

    def responder(estado: Estado, config) -> dict:
        cierre = estado.get("cierre")
        if cierre == "limite":
            tope = config.get("configurable", {}).get("max_pasos", limite)
            usadas = [tc["name"] for m in estado["mensajes"] if isinstance(m, AIMessage) for tc in m.tool_calls]
            texto = (f"Llegué al máximo de {tope} pasos sin terminar la consulta. Alcancé a usar: "
                     f"{', '.join(usadas) or 'ninguna herramienta'}. No registré nada en el sistema. "
                     "Conviene dividir el pedido o que un consultor siga desde acá.")
            return {"mensajes": [AIMessage(texto)]}
        if cierre == "error_modelo":
            texto = (f"No pude consultar al modelo ({estado['rechazo']['error']}). No ejecuté ninguna acción "
                     "pendiente. Probá de nuevo en un momento.")
            return {"mensajes": [AIMessage(texto)]}
        if cierre == "rechazada":
            r = estado["rechazo"]
            params = ", ".join(f"{k}={v!r}" for k, v in r["parametros"].items())
            texto = (f"No ejecuté {r['accion']} ({params}) porque {r['quien']} la rechazó: {r['motivo']}. "
                     "El sistema del cliente quedó sin cambios.")
            return {"mensajes": [AIMessage(texto)]}
        return {"cierre": "resuelto"}  # el último mensaje del modelo ya es la respuesta

    grafo = StateGraph(Estado)
    grafo.add_node("decidir", decidir)
    grafo.add_node("ejecutar_herramienta", ejecutar_herramienta)
    grafo.add_node("pedir_aprobacion", pedir_aprobacion)
    grafo.add_node("responder", responder)
    grafo.add_edge(START, "decidir")
    grafo.add_conditional_edges("decidir", despues_de_decidir,
                                ["ejecutar_herramienta", "pedir_aprobacion", "responder"])
    grafo.add_conditional_edges("pedir_aprobacion", despues_de_aprobacion, ["ejecutar_herramienta", "responder"])
    grafo.add_edge("ejecutar_herramienta", "decidir")
    grafo.add_edge("responder", END)
    return grafo.compile(checkpointer=checkpointer)


def _propiedades_y_requeridos(herramienta: BaseTool) -> tuple[dict, list]:
    esquema = herramienta.args_schema
    if isinstance(esquema, dict):  # herramientas MCP: el esquema JSON del servidor
        return esquema.get("properties", {}), esquema.get("required", [])
    json_schema = esquema.model_json_schema() if esquema is not None else {}
    return json_schema.get("properties", {}), json_schema.get("required", [])


def validar_argumentos(herramienta: BaseTool | None, args: dict) -> str | None:
    """Antes de pedir aprobación: que no falten parámetros obligatorios y que los valores cerrados (enum)
    sean de los permitidos. No se le pide a una persona que apruebe algo que el servidor va a rechazar."""
    if herramienta is None:
        return "La herramienta no existe para este usuario."
    propiedades, requeridos = _propiedades_y_requeridos(herramienta)
    faltan = [r for r in requeridos if r not in args and r != "aprobado_por"]
    if faltan:
        return f"Faltan parámetros obligatorios: {', '.join(faltan)}."
    for nombre, valor in args.items():
        prop = propiedades.get(nombre, {})
        permitidos = prop.get("enum") or ([prop["const"]] if "const" in prop else None)
        if permitidos is not None and valor not in permitidos:
            return f"{nombre}={valor!r} no está permitido. Valores válidos: {', '.join(map(str, permitidos))}."
    return None


def _normalizar(texto: str) -> str:
    return " ".join(str(texto).replace("“", '"').replace("”", '"').split()).lower()


def verificar_respaldo(mensajes: list[AnyMessage], args: dict) -> str | None:
    """La cita tiene que estar textual en un fragmento que buscar_documentos devolvió en esta conversación,
    y el documento tiene que ser el de ese fragmento. Si no, la escritura no llega a pedir aprobación."""
    cita = _normalizar(args.get("cita_respaldo", ""))
    documento = args.get("documento_respaldo", "")
    if len(cita) < 10:
        return "La cita de respaldo es demasiado corta."
    for m in mensajes:
        if isinstance(m, ToolMessage) and m.name == "buscar_documentos":
            try:
                fragmentos = json.loads(m.content)
            except (json.JSONDecodeError, TypeError):
                continue
            for f in fragmentos:
                if cita in _normalizar(f.get("texto", "")):
                    if f.get("documento") != documento:
                        return (f"La cita está en {f.get('documento')}, no en {documento}. "
                                "Corregí documento_respaldo.")
                    return None
    return ("La cita no aparece textual en ningún fragmento recuperado con buscar_documentos en esta conversación. "
            "Buscá la evidencia y copiá la cita sin cambios.")


def _a_json(valor):
    """Las herramientas MCP devuelven bloques de contenido; se pasan a texto plano para el modelo."""
    if isinstance(valor, list):
        textos = [b.get("text") for b in valor if isinstance(b, dict) and b.get("type") == "text"]
        if textos and len(textos) == len(valor):
            datos = []
            for t in textos:
                try:
                    datos.append(json.loads(t))
                except (json.JSONDecodeError, TypeError):
                    datos.append(t)
            return datos[0] if len(datos) == 1 else datos
    return valor


def estado_inicial(mensaje: str, usuario: dict) -> dict:
    """Cada consulta nueva arranca con el contador de pasos en cero, aunque el thread ya tenga historia."""
    from langchain_core.messages import HumanMessage

    return {"mensajes": [HumanMessage(mensaje)], "usuario": usuario, "pasos": 0,
            "pendiente_aprobacion": None, "cierre": None, "rechazo": None, "bloqueo": None}


if __name__ == "__main__":
    if "--mermaid" in sys.argv:
        class _ModeloNulo:
            def bind_tools(self, _):
                return self

        print(construir_grafo([], modelo=_ModeloNulo()).get_graph().draw_mermaid())
