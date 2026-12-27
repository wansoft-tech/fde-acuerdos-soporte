"""Sistema simulado y servidor MCP (las herramientas se llaman en proceso, sin red)."""

import asyncio
import json

import pytest

from src.mcp_servidor.servidor import mcp
from src.sistema import tickets


@pytest.fixture(autouse=True)
def base_temporal(tmp_path, monkeypatch):
    monkeypatch.setenv("SISTEMA_LAQ_DB", str(tmp_path / "sistema.sqlite"))
    tickets.reiniciar()


def test_registrar_deja_historial_con_quien_y_cuando():
    t = tickets.registrar_clasificacion(4601, "retrabajo", "13-historial-tickets", "cita de respaldo textual", "Laura")
    assert t["clasificacion"] == "retrabajo"
    h = t["historial"][0]
    assert (h["anterior"], h["nueva"], h["aprobado_por"]) == ("sin_clasificar", "retrabajo", "Laura") and h["fecha"]


@pytest.mark.parametrize("numero, clasif, cita, quien", [
    (4601, "urgente", "cita de respaldo textual", "Laura"),   # clasificación no permitida
    (4512, "retrabajo", "cita de respaldo textual", "Laura"),  # ticket cerrado
    (4601, "retrabajo", " ", "Laura"),                         # sin cita
    (4601, "retrabajo", "cita de respaldo textual", " "),      # sin aprobador
    (9999, "retrabajo", "cita de respaldo textual", "Laura"),  # no existe
])
def test_registros_invalidos_se_rechazan(numero, clasif, cita, quien):
    with pytest.raises(tickets.OperacionInvalida):
        tickets.registrar_clasificacion(numero, clasif, "01-alcance-implementacion", cita, quien)


def test_el_servidor_expone_lectura_y_escritura_con_parametros_tipados():
    herramientas = {h.name: h for h in asyncio.run(mcp.list_tools())}
    assert set(herramientas) == {"consultar_ticket", "listar_tickets", "registrar_clasificacion"}
    assert herramientas["consultar_ticket"].annotations.readOnlyHint is True
    assert herramientas["registrar_clasificacion"].annotations.readOnlyHint is False
    props = herramientas["registrar_clasificacion"].inputSchema["properties"]
    assert props["clasificacion"]["enum"] == ["retrabajo", "cambio_alcance"]
    assert props["numero"]["type"] == "integer"
    assert all(len(h.description) > 80 for h in herramientas.values())


def _llamar(nombre, args):
    """FastMCP devuelve bloques de texto (y, para listas, también el contenido estructurado)."""
    resultado = asyncio.run(mcp.call_tool(nombre, args))
    if isinstance(resultado, tuple):  # (bloques, {"result": ...})
        return resultado[1]["result"]
    datos = [json.loads(b.text) for b in resultado]
    return datos[0] if len(datos) == 1 else datos


def test_llamar_herramientas_del_servidor():
    assert _llamar("consultar_ticket", {"numero": 4601})["estado"] == "abierto"
    assert _llamar("consultar_ticket", {"numero": 1234})["encontrado"] is False
    assert {t["numero"] for t in _llamar("listar_tickets", {"estado": "abierto"})} == {4601, 4602, 4603}
    r = _llamar("registrar_clasificacion", {"numero": 4512, "clasificacion": "retrabajo",
                                            "documento_respaldo": "01-alcance-implementacion", "cita_respaldo": "una cita textual",
                                            "aprobado_por": "Laura"})
    assert r["registrado"] is False and "cerrado" in r["motivo"]


def test_recurso_de_solo_lectura_con_los_tickets_sin_clasificar():
    recursos = asyncio.run(mcp.list_resources())
    assert [str(r.uri) for r in recursos] == ["tickets://sin-clasificar"]
    contenido = asyncio.run(mcp.read_resource("tickets://sin-clasificar"))
    numeros = {t["numero"] for t in json.loads(list(contenido)[0].content)}
    assert numeros == {4601, 4602, 4603, 4604}


def test_las_descripciones_llevan_a_revisar_antecedentes_antes_de_clasificar():
    herramientas = {h.name: " ".join(h.description.split()) for h in asyncio.run(mcp.list_tools())}
    escritura = herramientas["registrar_clasificacion"]
    assert "historial" in escritura and 'listar_tickets(estado="cerrado")' in escritura and "NO la uses" in escritura
    assert "antecedente" in herramientas["listar_tickets"]
    assert "historial de tickets" in herramientas["consultar_ticket"]


def test_solo_acepta_como_respaldo_documentos_de_acuerdo():
    from src.mcp_servidor.servidor import DOCUMENTOS_DE_ACUERDO

    esquema = {h.name: h for h in asyncio.run(mcp.list_tools())}["registrar_clasificacion"].inputSchema
    permitidos = esquema["properties"]["documento_respaldo"]["enum"]
    assert permitidos == list(DOCUMENTOS_DE_ACUERDO)
    assert "01-alcance-implementacion" in permitidos and "04-acta-2026-07-08-cambios" in permitidos
    for no_acuerdo in ("13-historial-tickets", "07-ticket-4512", "09-notas-internas-cuenta", "11-propuesta-economica"):
        assert no_acuerdo not in permitidos


@pytest.mark.parametrize("documento", ["13-historial-tickets", "07-ticket-4512", "documento-inventado"])
def test_el_servidor_rechaza_respaldos_que_no_son_acuerdos(documento):
    with pytest.raises(Exception):
        asyncio.run(mcp.call_tool("registrar_clasificacion", {
            "numero": 4601, "clasificacion": "retrabajo", "documento_respaldo": documento,
            "cita_respaldo": "Un vendedor no veía las retenciones en su reporte de cobranzas.", "aprobado_por": "Laura"}))
    assert tickets.consultar_ticket(4601)["clasificacion"] == "sin_clasificar"
