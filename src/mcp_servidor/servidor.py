"""Servidor MCP del sistema de tickets de Distribuidora Las Acequias (LAQ).

Expone el sistema del cliente al agente. Dos herramientas de lectura y una de escritura.
El servidor no decide quién puede escribir: lo decide el agente, que pide aprobación humana antes
de llamar a la herramienta de escritura. Las anotaciones MCP (readOnlyHint / destructiveHint)
marcan cuál es cuál para cualquier cliente.

Uso (transporte stdio, lo lanza el cliente):
    python -m src.mcp_servidor.servidor
"""

from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from src.sistema import tickets

mcp = FastMCP("sistema-tickets-laq", log_level="WARNING")

LECTURA = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
ESCRITURA = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)


@mcp.tool(annotations=LECTURA)
def consultar_ticket(
    numero: int = Field(description="Número del ticket, por ejemplo 4601.", ge=1000, le=99999),
) -> dict:
    """Devuelve un ticket de soporte de LAQ con su estado, su clasificación actual (sin_clasificar,
    retrabajo o cambio_alcance), el documento y la cita que la respaldan, las horas cargadas y el
    historial de cambios de clasificación. Usala cuando la consulta nombra un ticket por su número.
    Si el ticket no existe, devuelve {"encontrado": false}."""
    ticket = tickets.consultar_ticket(numero)
    return {"encontrado": False, "numero": numero} if ticket is None else {"encontrado": True, **ticket}


@mcp.tool(annotations=LECTURA)
def listar_tickets(
    estado: Literal["abierto", "en_curso", "cerrado", "todos"] = Field(
        default="abierto", description="Filtra por estado. 'todos' devuelve todos los tickets."),
) -> list[dict]:
    """Lista los tickets de soporte de LAQ con número, título, estado y clasificación. Usala para
    saber qué tickets hay o cuáles faltan clasificar; para ver el detalle de uno, usá consultar_ticket."""
    return tickets.listar_tickets(estado)


@mcp.tool(annotations=ESCRITURA)
def registrar_clasificacion(
    numero: int = Field(description="Número del ticket a clasificar.", ge=1000, le=99999),
    clasificacion: Literal["retrabajo", "cambio_alcance"] = Field(
        description="retrabajo: algo aceptado dejó de funcionar y se corrige sin cargo. "
                    "cambio_alcance: algo que no estaba acordado y se cotiza."),
    documento_respaldo: str = Field(
        description="Id del documento del cliente que respalda la clasificación, tal como lo devolvió "
                    "buscar_documentos (por ejemplo 01-alcance-implementacion).", min_length=3),
    cita_respaldo: str = Field(
        description="Frase copiada textual del documento que justifica la clasificación.", min_length=10),
    aprobado_por: str = Field(description="Nombre de la persona que aprobó el registro.", min_length=2),
) -> dict:
    """ESCRITURA en el sistema del cliente. Registra la clasificación de un ticket abierto como retrabajo
    o cambio de alcance, con el documento y la cita que la respaldan, y deja el cambio en el historial
    (quién y cuándo). Solo se ejecuta después de que un consultor lo apruebe. No sirve para tickets
    cerrados. Antes de usarla, buscá la evidencia con buscar_documentos."""
    try:
        ticket = tickets.registrar_clasificacion(numero, clasificacion, documento_respaldo, cita_respaldo, aprobado_por)
    except tickets.OperacionInvalida as exc:
        return {"registrado": False, "motivo": str(exc)}
    return {"registrado": True, "ticket": ticket}


@mcp.resource("tickets://sin-clasificar", name="tickets_sin_clasificar", mime_type="application/json",
              description="Tickets abiertos o en curso que todavía no tienen clasificación. Solo lectura.")
def tickets_sin_clasificar() -> list[dict]:
    return [t for t in tickets.listar_tickets("todos")
            if t["estado"] != "cerrado" and t["clasificacion"] == "sin_clasificar"]


if __name__ == "__main__":
    mcp.run()  # stdio
