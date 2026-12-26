"""Cliente de prueba del servidor MCP: lista las herramientas y llama a una.

Uso:
    python -m src.mcp_servidor.cliente
    python -m src.mcp_servidor.cliente --ticket 4601
"""

import argparse
import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src.sistema.tickets import RAIZ


def parametros_servidor() -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", "src.mcp_servidor.servidor"], cwd=str(RAIZ))


async def probar(numero: int) -> None:
    async with stdio_client(parametros_servidor()) as (lectura, escritura):
        async with ClientSession(lectura, escritura) as sesion:
            info = await sesion.initialize()
            print(f"Servidor: {info.serverInfo.name} (protocolo MCP {info.protocolVersion})\n")
            herramientas = (await sesion.list_tools()).tools
            print(f"Herramientas ({len(herramientas)}):")
            for h in herramientas:
                tipo = "lectura" if h.annotations and h.annotations.readOnlyHint else "ESCRITURA"
                params = ", ".join(f"{n}: {'|'.join(p['enum']) if 'enum' in p else p.get('type', '?')}"
                                   for n, p in h.inputSchema.get("properties", {}).items())
                print(f"\n- {h.name}({params})  [{tipo}]")
                print("  " + " ".join(h.description.split()))
            recursos = (await sesion.list_resources()).resources
            print(f"\nRecursos ({len(recursos)}): " + ", ".join(f"{r.uri} ({r.description})" for r in recursos))
            print(f"\nLlamada: consultar_ticket(numero={numero})")
            resultado = await sesion.call_tool("consultar_ticket", {"numero": numero})
            datos = resultado.structuredContent or json.loads(resultado.content[0].text)
            print(json.dumps(datos, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="Lista las herramientas del servidor MCP y llama a consultar_ticket.")
    parser.add_argument("--ticket", type=int, default=4601)
    asyncio.run(probar(parser.parse_args().ticket))
    return 0


if __name__ == "__main__":
    sys.exit(main())
