import json
from pathlib import Path

import pytest

from src.contratos import Entrada
from src.proveedores import ProveedorSimulado, RespuestaLLM
from src.rag.busqueda import FragmentoRecuperado, fusionar_rrf, tokenizar
from src.rag.documentos import DocumentoInvalido, leer_carpeta, leer_documento
from src.rag.fragmentar import CONFIGS, fragmentar, ventanas
from src.rag.ingestar import CARPETA_POR_DEFECTO
from src.rag.responder import SIN_EVIDENCIA, validar_con_citas

ENTRADA = Entrada(consulta="¿El reporte de cobranzas por vendedor estaba en el alcance?", cliente="LAQ",
                  rol="consultor", canal="ticket")
FRAGMENTO = FragmentoRecuperado(
    documento="01-alcance-implementacion", fragmento_id="01-alcance-implementacion#03", seccion="Reportes incluidos",
    titulo="Documento de alcance", puntaje=0.03,
    texto="REP-COB-07: cobranzas por vendedor, con el detalle de recibos y retenciones de cada vendedor.",
)
BASE = {
    "tipo_consulta": "pregunta_acuerdo", "clasificacion_preliminar": "indeterminada", "tema": "Reporte de cobranzas",
    "terminos_busqueda": ["REP-COB-07"], "respuesta_sugerida": "Sí, el reporte de cobranzas por vendedor está incluido.",
    "requiere_repreguntar": False, "pregunta_al_cliente": None, "confianza": 0.9,
}


def llm(datos: dict) -> RespuestaLLM:
    return RespuestaLLM(texto=json.dumps(datos, ensure_ascii=False), tokens_entrada=1, tokens_salida=1)


# --- Documentos y fragmentos ---

def test_todos_los_documentos_declaran_roles():
    docs = leer_carpeta(CARPETA_POR_DEFECTO)
    assert len(docs) >= 10 and all(d.roles for d in docs)


def test_documento_sin_roles_no_se_ingiere(tmp_path: Path):
    ruta = tmp_path / "x.md"
    ruta.write_text("---\ntitulo: X\n---\n## A\ntexto", encoding="utf-8")
    with pytest.raises(DocumentoInvalido):
        leer_documento(ruta)


@pytest.mark.parametrize("config", CONFIGS)
def test_cada_fragmento_lleva_documento_seccion_y_roles(config):
    doc = leer_documento(CARPETA_POR_DEFECTO / "09-notas-internas-cuenta.md")
    for f in fragmentar(doc, CONFIGS[config], "LAQ"):
        m = f.metadatos
        assert m["documento"] == "09-notas-internas-cuenta" and m["seccion"] and m["fragmento_id"]
        assert m["roles"] == "consultor" and m["lee_consultor"] is True and m["lee_cliente"] is False


def test_ventanas_respetan_tamano_y_no_cortan_palabras():
    texto = " ".join(f"palabra{i}" for i in range(200))
    for _, pieza in ventanas(texto, 250, 50):
        assert len(pieza) <= 250 and not pieza.startswith("alabra")


# --- Búsqueda ---

def test_tokenizar_conserva_codigos_y_saca_tildes():
    tokens = tokenizar("¿Qué hace el REP-COB-07 en Luján?")
    assert "rep-cob-07" in tokens and "07" in tokens and "lujan" in tokens and "que" not in tokens


def test_rrf_premia_lo_que_aparece_en_las_dos_listas():
    a, b, c = (FRAGMENTO.model_copy(update={"fragmento_id": i}) for i in "abc")
    fusion = fusionar_rrf([a, b], [b, c])
    assert [f.fragmento_id for f in fusion] == ["b", "a", "c"]


# --- Citas y requiere_humano ---

def test_cita_textual_valida():
    datos = {**BASE, "evidencia": "completa",
             "citas": [{"fragmento_id": FRAGMENTO.fragmento_id, "cita_literal": "cobranzas por vendedor, con el detalle de recibos"}]}
    salida, errores = validar_con_citas(llm(datos), ENTRADA, [FRAGMENTO])
    assert salida is not None and errores == []


def test_cita_inventada_se_rechaza():
    datos = {**BASE, "evidencia": "completa",
             "citas": [{"fragmento_id": FRAGMENTO.fragmento_id, "cita_literal": "el reporte se entrega sin cargo adicional"}]}
    _, errores = validar_con_citas(llm(datos), ENTRADA, [FRAGMENTO])
    assert errores[0].tipo == "cita_no_textual"


def test_cita_de_un_fragmento_no_recuperado_se_rechaza():
    datos = {**BASE, "evidencia": "completa",
             "citas": [{"fragmento_id": "09-notas-internas-cuenta#02", "cita_literal": "lleva 6 horas de desarrollo"}]}
    _, errores = validar_con_citas(llm(datos), ENTRADA, [FRAGMENTO])
    assert errores[0].tipo == "cita_fragmento_inexistente"


def test_evidencia_sin_citas_se_rechaza():
    _, errores = validar_con_citas(llm({**BASE, "evidencia": "completa", "citas": []}), ENTRADA, [FRAGMENTO])
    assert errores[0].campo == "citas"


@pytest.fixture(scope="module")
def coleccion(tmp_path_factory):
    from src.rag.embeddings import EmbebedorSimulado
    from src.rag.ingestar import ingestar

    return ingestar(CARPETA_POR_DEFECTO, "seccion_600", EmbebedorSimulado(), tmp_path_factory.mktemp("chroma"))


def test_sin_evidencia_requiere_humano(coleccion):
    from src.rag.embeddings import EmbebedorSimulado
    from src.rag.responder import responder

    datos = {**BASE, "respuesta_sugerida": "No encontré un acuerdo sobre eso.", "evidencia": "ninguna", "citas": []}
    r = responder(ENTRADA, ProveedorSimulado([json.dumps(datos)]), coleccion=coleccion, embebedor=EmbebedorSimulado())
    assert r.ok and r.requiere_humano and r.fuentes == []
    assert r.salida.respuesta_sugerida == SIN_EVIDENCIA


def test_respuesta_con_fuentes(coleccion):
    from src.rag.embeddings import EmbebedorSimulado
    from src.rag.responder import responder

    def cita_el_primer_fragmento(sistema: str, usuario: str) -> str:
        bloque = usuario.split('<fragmento id="', 1)[1]
        fid, resto = bloque.split('"', 1)
        frase = resto.split(">\n", 1)[1].split("\n")[1][:60]
        return json.dumps({**BASE, "evidencia": "completa", "citas": [{"fragmento_id": fid, "cita_literal": frase}]})

    r = responder(ENTRADA, ProveedorSimulado([cita_el_primer_fragmento]), coleccion=coleccion,
                  embebedor=EmbebedorSimulado())
    assert r.ok and not r.requiere_humano
    assert r.fuentes and r.fuentes[0].fragmento_id in r.fragmentos_recuperados


def test_evidencia_parcial_deriva_pero_conserva_las_fuentes(coleccion):
    from src.rag.embeddings import EmbebedorSimulado
    from src.rag.responder import responder

    def parcial(sistema: str, usuario: str) -> str:
        bloque = usuario.split('<fragmento id="', 1)[1]
        fid, resto = bloque.split('"', 1)
        frase = resto.split(">\n", 1)[1].split("\n")[1][:60]
        return json.dumps({**BASE, "evidencia": "parcial", "citas": [{"fragmento_id": fid, "cita_literal": frase}]})

    r = responder(ENTRADA, ProveedorSimulado([parcial]), coleccion=coleccion, embebedor=EmbebedorSimulado())
    assert r.ok and r.requiere_humano and r.evidencia == "parcial"
    assert r.fuentes and r.salida.respuesta_sugerida != SIN_EVIDENCIA
