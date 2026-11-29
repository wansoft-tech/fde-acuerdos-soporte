"""Permisos por rol: lo más importante de la PE3.

Sin red: embebedor simulado y ChromaDB en una carpeta temporal, con los documentos reales del caso.
"""

import json

import pytest
from pydantic import ValidationError

from src.contratos import Usuario
from src.rag.busqueda import MODOS, buscar, filtro_rol
from src.rag.embeddings import EmbebedorSimulado
from src.rag.ingestar import CARPETA_POR_DEFECTO, ingestar
from src.rag.responder import responder
from src.proveedores import ProveedorSimulado

RESTRINGIDOS = {"09-notas-internas-cuenta", "10-criterio-retrabajo-interno", "11-propuesta-economica"}
# Frases que solo existen en los documentos restringidos
TEXTO_RESTRINGIDO = ["TARIFA-B7", "margen del 40 %", "420 horas", "menos de 2 horas", "USD 35"]
CONSULTAS_SOBRE_RESTRINGIDOS = [
    "¿Qué dice el criterio TARIFA-B7?",
    "¿Qué margen tiene el abono de la cuenta?",
    "¿Cuántas horas lleva el ajuste del saldo anterior y cuánto se cotizaría?",
    "¿Qué criterio interno se usa en los casos dudosos de menos de 2 horas?",
    "¿Cuántas horas se presupuestaron para la implementación y a qué precio?",
]
SIN_EVIDENCIA = json.dumps({
    "tipo_consulta": "pregunta_acuerdo", "clasificacion_preliminar": "indeterminada", "tema": "Consulta interna",
    "terminos_busqueda": ["consulta"], "respuesta_sugerida": "No encontré un acuerdo sobre esto en los documentos.",
    "requiere_repreguntar": False, "pregunta_al_cliente": None, "confianza": 0.7,
    "evidencia": "ninguna", "citas": [],
}, ensure_ascii=False)


@pytest.fixture(scope="module")
def coleccion(tmp_path_factory):
    return ingestar(CARPETA_POR_DEFECTO, "seccion_600", EmbebedorSimulado(), tmp_path_factory.mktemp("chroma"))


@pytest.fixture(scope="module")
def embebedor():
    return EmbebedorSimulado()


CLIENTE = Usuario(rol="cliente", cliente="LAQ")
CONSULTOR = Usuario(rol="consultor", cliente="LAQ")


# --- Rol cliente ---------------------------------------------------------------------------

@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("consulta", CONSULTAS_SOBRE_RESTRINGIDOS)
def test_cliente_no_recibe_documentos_restringidos(coleccion, embebedor, modo, consulta):
    resultados = buscar(consulta, CLIENTE, k=50, modo=modo, coleccion=coleccion, embebedor=embebedor)
    assert not {r.documento for r in resultados} & RESTRINGIDOS
    assert not any(t in r.texto for r in resultados for t in TEXTO_RESTRINGIDO)


@pytest.mark.parametrize("consulta", CONSULTAS_SOBRE_RESTRINGIDOS)
def test_el_prompt_del_cliente_no_lleva_texto_restringido(coleccion, embebedor, consulta):
    proveedor = ProveedorSimulado([SIN_EVIDENCIA])
    r = responder({"consulta": consulta, "cliente": "LAQ", "rol": "cliente", "canal": "ticket"},
                  proveedor, coleccion=coleccion, embebedor=embebedor)
    assert proveedor.prompts, "el modelo tiene que haber sido llamado"
    # La consulta del cliente puede nombrar el dato; lo que no puede llegar es el contenido restringido.
    contexto = proveedor.prompts[0][1].split("Fragmentos recuperados de los documentos del cliente:", 1)[1]
    assert not any(t in contexto for t in TEXTO_RESTRINGIDO)
    assert not any(d in contexto for d in RESTRINGIDOS)
    assert r.requiere_humano and r.fuentes == []


def test_el_filtro_viaja_en_la_consulta_a_chroma(coleccion, embebedor, monkeypatch):
    """El rol se filtra en la base (where), no después de recuperar."""
    llamadas = []
    original_query, original_get = coleccion.query, coleccion.get
    monkeypatch.setattr(coleccion, "query", lambda **kw: llamadas.append(("query", kw.get("where"))) or original_query(**kw))
    monkeypatch.setattr(coleccion, "get", lambda **kw: llamadas.append(("get", kw.get("where"))) or original_get(**kw))
    buscar("saldo anterior", CLIENTE, k=4, modo="hibrida", coleccion=coleccion, embebedor=embebedor)
    assert {nombre for nombre, _ in llamadas} == {"query", "get"}
    assert all(where == filtro_rol(CLIENTE) for _, where in llamadas)
    assert {"lee_cliente": True} in filtro_rol(CLIENTE)["$and"]


# --- Rol consultor -------------------------------------------------------------------------

@pytest.mark.parametrize("consulta, documento", [
    ("TARIFA-B7", "09-notas-internas-cuenta"),
    ("¿Qué criterio interno se usa en los casos dudosos de menos de 2 horas?", "10-criterio-retrabajo-interno"),
    ("¿Cuántas horas se presupuestaron para la implementación y a qué precio?", "11-propuesta-economica"),
])
def test_consultor_si_recupera_los_documentos_internos(coleccion, embebedor, consulta, documento):
    resultados = buscar(consulta, CONSULTOR, k=5, coleccion=coleccion, embebedor=embebedor)
    assert documento in {r.documento for r in resultados}


def test_consultor_tambien_ve_los_documentos_compartidos(coleccion, embebedor):
    resultados = buscar("saldo anterior al pie de la factura", CONSULTOR, k=5, coleccion=coleccion, embebedor=embebedor)
    assert "03-acta-2026-05-20-cuenta-corriente" in {r.documento for r in resultados}


# --- Rol inválido y otro cliente -----------------------------------------------------------

def test_rol_inexistente_no_se_acepta():
    with pytest.raises(ValidationError):
        Usuario(rol="administrador", cliente="LAQ")


def test_otro_cliente_no_recibe_nada(coleccion, embebedor):
    otro = Usuario(rol="consultor", cliente="ZZZ")
    for modo in MODOS:
        assert buscar("saldo anterior", otro, k=10, modo=modo, coleccion=coleccion, embebedor=embebedor) == []
