"""Herramientas del agente: buscar_documentos (el RAG de la PE3) y las del servidor MCP de tickets."""

import asyncio
import json
import sys

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from src.contratos import Rol, Usuario
from src.rag.busqueda import buscar
from src.sistema.tickets import RAIZ

def es_escritura(herramienta: BaseTool) -> bool:
    """Toda herramienta que no esté marcada como de solo lectura se trata como escritura y pasa por
    aprobación humana. La marca sale de las anotaciones MCP del servidor (readOnlyHint): una herramienta
    de escritura nueva queda protegida sin tocar el grafo."""
    return (herramienta.metadata or {}).get("readOnlyHint") is not True


class ArgsBuscar(BaseModel):
    consulta: str = Field(description="Qué buscar en los documentos del cliente, en palabras de la consulta.", min_length=3)


def crear_buscar_documentos(usuario: Usuario, k: int = 4, coleccion=None, embebedor=None) -> BaseTool:
    """El rol del usuario viaja en la herramienta, no en lo que escribe el modelo: el filtro no se puede saltear."""

    async def buscar_documentos(consulta: str) -> str:
        fragmentos = await asyncio.to_thread(buscar, consulta, usuario, k, "hibrida", coleccion, embebedor)
        return json.dumps([{"documento": f.documento, "fragmento_id": f.fragmento_id, "seccion": f.seccion,
                            "texto": f.texto} for f in fragmentos], ensure_ascii=False)

    return StructuredTool.from_function(
        coroutine=buscar_documentos,
        name="buscar_documentos",
        description=("Busca en los documentos del cliente (alcance, actas, procedimientos, catálogo de desarrollos, "
                     "productos, tickets e historial) lo que se acordó sobre un tema. Devuelve hasta 4 fragmentos con "
                     "documento, fragmento_id, sección y texto. Usala antes de afirmar qué se acordó o de clasificar."),
        args_schema=ArgsBuscar,
        metadata={"readOnlyHint": True},
    )


def conexion_mcp() -> dict:
    return {"tickets": {"transport": "stdio", "command": sys.executable,
                        "args": ["-m", "src.mcp_servidor.servidor"], "cwd": str(RAIZ)}}


async def herramientas_mcp() -> list[BaseTool]:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    return await MultiServerMCPClient(conexion_mcp()).get_tools()


async def crear_herramientas(usuario: Usuario) -> list[BaseTool]:
    """El consultor usa el RAG y el sistema de tickets. El cliente solo los documentos que su rol puede leer."""
    herramientas = [crear_buscar_documentos(usuario)]
    if usuario.rol == Rol.consultor:
        herramientas += await herramientas_mcp()
    return herramientas
