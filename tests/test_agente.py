"""Agente: bucle con límite, aprobación humana (aprobada y rechazada), estado persistente y roles.

Sin red: modelo con guion fijo, herramientas que llaman al sistema simulado en una base temporal.
"""

import asyncio
import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from src.agente.grafo import construir_grafo, estado_inicial
from src.agente.herramientas import crear_herramientas
from src.contratos import Usuario
from src.sistema import tickets

CITA = "La aplicación para repartidores no estaba en el alcance"
FRAGMENTO = {"documento": "04-acta-2026-07-08-cambios", "fragmento_id": "04-acta-2026-07-08-cambios#03",
             "seccion": "Decisiones", "texto": f"Decisiones\n- {CITA}: el documento de alcance excluye los desarrollos."}
USUARIO = {"nombre": "Tomás", "rol": "consultor", "cliente": "LAQ"}


@pytest.fixture(autouse=True)
def base_temporal(tmp_path, monkeypatch):
    monkeypatch.setenv("SISTEMA_LAQ_DB", str(tmp_path / "sistema.sqlite"))
    tickets.reiniciar()


class ModeloGuionado:
    """Devuelve las respuestas en orden; repite la última si se le piden más."""

    def __init__(self, respuestas):
        self.respuestas, self.llamadas = list(respuestas), 0

    def bind_tools(self, herramientas):
        self.herramientas = [h.name for h in herramientas]
        return self

    async def ainvoke(self, mensajes):
        r = self.respuestas[min(self.llamadas, len(self.respuestas) - 1)]
        self.llamadas += 1
        return r


def llamada(nombre, args, i):
    return AIMessage("", tool_calls=[{"name": nombre, "args": args, "id": f"c{i}"}])


def herramientas_falsas():
    async def buscar_documentos(consulta: str) -> str:
        return json.dumps([FRAGMENTO], ensure_ascii=False)

    async def registrar_clasificacion(numero: int, clasificacion: str, documento_respaldo: str, cita_respaldo: str,
                                      aprobado_por: str) -> dict:
        return {"registrado": True, "ticket": tickets.registrar_clasificacion(
            numero, clasificacion, documento_respaldo, cita_respaldo, aprobado_por)}

    # Como en el servidor MCP: la lectura lleva readOnlyHint=True; la escritura no.
    return [StructuredTool.from_function(coroutine=buscar_documentos, name="buscar_documentos", description="RAG",
                                         metadata={"readOnlyHint": True}),
            StructuredTool.from_function(coroutine=registrar_clasificacion, name="registrar_clasificacion",
                                         description="escritura", metadata={"readOnlyHint": False})]


REGISTRO = {"numero": 4602, "clasificacion": "cambio_alcance", "documento_respaldo": "04-acta-2026-07-08-cambios",
            "cita_respaldo": CITA, "aprobado_por": "lo que escriba el modelo"}
GUION_ESCRITURA = [llamada("buscar_documentos", {"consulta": "app repartidores"}, 1),
                   llamada("registrar_clasificacion", REGISTRO, 2),
                   AIMessage("Listo: registré el 4602 como cambio de alcance.")]


def correr(grafo, entrada, thread="t"):
    config = {"configurable": {"thread_id": thread}}

    async def _():
        async for _ in grafo.astream(entrada, config, stream_mode="updates"):
            pass
        return await grafo.aget_state(config)

    return asyncio.run(_())


def test_consulta_sin_escritura_responde_sin_pausar():
    modelo = ModeloGuionado([llamada("buscar_documentos", {"consulta": "alcance"}, 1), AIMessage("Sí, estaba.")])
    grafo = construir_grafo(herramientas_falsas(), modelo, InMemorySaver())
    estado = correr(grafo, estado_inicial("¿Estaba en el alcance?", USUARIO))
    assert estado.next == () and estado.values["cierre"] == "resuelto" and estado.values["pasos"] == 2


def test_escritura_se_pausa_y_aprobada_se_ejecuta():
    grafo = construir_grafo(herramientas_falsas(), ModeloGuionado(GUION_ESCRITURA), InMemorySaver())
    estado = correr(grafo, estado_inicial("Clasificá el 4602", USUARIO))
    assert estado.next == ("pedir_aprobacion",)
    assert estado.values["pendiente_aprobacion"]["herramienta"] == "registrar_clasificacion"
    assert estado.interrupts[0].value["parametros"]["numero"] == 4602
    assert tickets.consultar_ticket(4602)["clasificacion"] == "sin_clasificar"  # todavía no escribió

    estado = correr(grafo, Command(resume={"aprobado": True, "quien": "Laura"}))
    ticket = tickets.consultar_ticket(4602)
    assert ticket["clasificacion"] == "cambio_alcance"
    assert ticket["historial"][0]["aprobado_por"] == "Laura"  # quien aprobó, no lo que escribió el modelo
    assert estado.values["cierre"] == "resuelto"


def test_rechazada_no_se_ejecuta_y_se_lo_cuenta_al_usuario():
    grafo = construir_grafo(herramientas_falsas(), ModeloGuionado(GUION_ESCRITURA), InMemorySaver())
    correr(grafo, estado_inicial("Clasificá el 4602", USUARIO))
    estado = correr(grafo, Command(resume={"aprobado": False, "quien": "Laura", "motivo": "falta hablarlo"}))
    assert tickets.consultar_ticket(4602)["clasificacion"] == "sin_clasificar"
    final = estado.values["mensajes"][-1].text
    assert estado.values["cierre"] == "rechazada" and "Laura" in final and "falta hablarlo" in final


def test_llega_al_limite_de_pasos_con_mensaje_claro():
    modelo = ModeloGuionado([llamada("buscar_documentos", {"consulta": f"q{i}"}, i) for i in range(10)])
    grafo = construir_grafo(herramientas_falsas(), modelo, InMemorySaver(), max_pasos=3)
    estado = correr(grafo, estado_inicial("Revisá todo", USUARIO))
    assert estado.values["cierre"] == "limite" and estado.values["pasos"] == 3 and modelo.llamadas == 3
    assert "máximo de 3 pasos" in estado.values["mensajes"][-1].text


def test_el_limite_se_configura_por_conversacion():
    modelo = ModeloGuionado([llamada("buscar_documentos", {"consulta": f"q{i}"}, i) for i in range(10)])
    grafo = construir_grafo(herramientas_falsas(), modelo, InMemorySaver(), max_pasos=6)
    config = {"configurable": {"thread_id": "t", "max_pasos": 2}}

    async def _():
        async for _ in grafo.astream(estado_inicial("Revisá todo", USUARIO), config, stream_mode="updates"):
            pass
        return await grafo.aget_state(config)

    assert asyncio.run(_()).values["pasos"] == 2


def test_cita_inventada_no_llega_a_pedir_aprobacion():
    inventada = {**REGISTRO, "cita_respaldo": "La app de repartidores se cotiza a USD 4000"}
    modelo = ModeloGuionado([llamada("buscar_documentos", {"consulta": "app"}, 1),
                             llamada("registrar_clasificacion", inventada, 2), AIMessage("No pude registrarlo.")])
    grafo = construir_grafo(herramientas_falsas(), modelo, InMemorySaver())
    estado = correr(grafo, estado_inicial("Clasificá el 4602", USUARIO))
    assert estado.next == ()  # no se pausó
    bloqueo = [m for m in estado.values["mensajes"] if getattr(m, "name", None) == "registrar_clasificacion"][0]
    assert "no aparece textual" in bloqueo.content
    assert tickets.consultar_ticket(4602)["clasificacion"] == "sin_clasificar"


def test_retoma_el_mismo_thread_desde_otra_instancia(tmp_path):
    ruta = str(tmp_path / "checkpoints.sqlite")

    async def primera_sesion():
        async with AsyncSqliteSaver.from_conn_string(ruta) as cp:
            grafo = construir_grafo(herramientas_falsas(), ModeloGuionado(GUION_ESCRITURA), cp)
            config = {"configurable": {"thread_id": "retomada"}}
            async for _ in grafo.astream(estado_inicial("Clasificá el 4602", USUARIO), config, stream_mode="updates"):
                pass

    async def segunda_sesion():  # otra instancia, otro modelo: solo comparte la base de checkpoints
        async with AsyncSqliteSaver.from_conn_string(ruta) as cp:
            grafo = construir_grafo(herramientas_falsas(), ModeloGuionado(GUION_ESCRITURA[2:]), cp)
            config = {"configurable": {"thread_id": "retomada"}}
            previo = await grafo.aget_state(config)
            assert previo.values["pendiente_aprobacion"]["parametros"]["numero"] == 4602
            async for _ in grafo.astream(Command(resume={"aprobado": True, "quien": "Laura"}), config,
                                         stream_mode="updates"):
                pass
            return await grafo.aget_state(config)

    asyncio.run(primera_sesion())
    estado = asyncio.run(segunda_sesion())
    assert estado.values["cierre"] == "resuelto"
    assert tickets.consultar_ticket(4602)["clasificacion"] == "cambio_alcance"


def test_el_cliente_no_recibe_herramientas_del_sistema_ni_de_escritura():
    nombres = [h.name for h in asyncio.run(crear_herramientas(Usuario(rol="cliente", cliente="LAQ")))]
    assert nombres == ["buscar_documentos"]


def test_escritura_sin_aprobacion_nunca_se_ejecuta():
    """Si el modelo pide escribir y leer a la vez sin respaldo, la escritura igual queda bloqueada."""
    sin_respaldo = AIMessage("", tool_calls=[{"name": "registrar_clasificacion", "args": REGISTRO, "id": "c1"}])
    grafo = construir_grafo(herramientas_falsas(), ModeloGuionado([sin_respaldo, AIMessage("No.")]), InMemorySaver())
    estado = correr(grafo, estado_inicial("Clasificá el 4602", USUARIO))
    assert estado.next == () and tickets.consultar_ticket(4602)["clasificacion"] == "sin_clasificar"


def test_si_el_modelo_falla_cierra_con_mensaje_claro_y_no_ejecuta_nada():
    class ModeloQueFalla(ModeloGuionado):
        async def ainvoke(self, mensajes):
            raise RuntimeError("429 RESOURCE_EXHAUSTED")

    grafo = construir_grafo(herramientas_falsas(), ModeloQueFalla([]), InMemorySaver())
    estado = correr(grafo, estado_inicial("Clasificá el 4602", USUARIO))
    assert estado.values["cierre"] == "error_modelo" and "429" in estado.values["mensajes"][-1].text
    assert tickets.consultar_ticket(4602)["clasificacion"] == "sin_clasificar"


def test_una_herramienta_sin_marca_de_lectura_se_trata_como_escritura():
    """Una herramienta nueva sin readOnlyHint=True queda protegida por defecto."""
    async def borrar_ticket(numero: int) -> str:
        tickets.reiniciar()
        return "borrado"

    nueva = StructuredTool.from_function(coroutine=borrar_ticket, name="borrar_ticket", description="nueva")
    pide = AIMessage("", tool_calls=[{"name": "borrar_ticket", "args": {"numero": 4602}, "id": "c1"}])
    grafo = construir_grafo(herramientas_falsas() + [nueva], ModeloGuionado([pide, AIMessage("No.")]), InMemorySaver())
    estado = correr(grafo, estado_inicial("Borrá el 4602", USUARIO))
    assert estado.next == ("pedir_aprobacion",)  # se pausó: no corrió sin permiso
    assert estado.values["pendiente_aprobacion"]["herramienta"] == "borrar_ticket"
    assert tickets.consultar_ticket(4602)["clasificacion"] == "sin_clasificar"


def test_respaldo_fuera_de_los_valores_permitidos_no_llega_a_pedir_aprobacion():
    """Si el esquema de la herramienta limita documento_respaldo, el grafo lo valida antes de molestar a la persona."""
    from typing import Literal

    from pydantic import BaseModel

    class Args(BaseModel):
        numero: int
        clasificacion: Literal["retrabajo", "cambio_alcance"]
        documento_respaldo: Literal["04-acta-2026-07-08-cambios"]
        cita_respaldo: str
        aprobado_por: str

    async def registrar(**kwargs) -> str:
        return "no debería ejecutarse"

    escritura = StructuredTool.from_function(coroutine=registrar, name="registrar_clasificacion",
                                             description="escritura", args_schema=Args, metadata={"readOnlyHint": False})
    lectura = herramientas_falsas()[0]
    con_historial = {**REGISTRO, "documento_respaldo": "13-historial-tickets"}
    modelo = ModeloGuionado([llamada("buscar_documentos", {"consulta": "app"}, 1),
                             llamada("registrar_clasificacion", con_historial, 2), AIMessage("No pude registrarlo.")])
    grafo = construir_grafo([lectura, escritura], modelo, InMemorySaver())
    estado = correr(grafo, estado_inicial("Clasificá el 4602", USUARIO))
    assert estado.next == ()
    bloqueo = [m for m in estado.values["mensajes"] if getattr(m, "name", None) == "registrar_clasificacion"][0]
    assert "no está permitido" in bloqueo.content
