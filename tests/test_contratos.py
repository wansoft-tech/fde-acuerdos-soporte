import pytest
from pydantic import ValidationError

from src.contratos import Entrada, Rol, Salida

ENTRADA = {"consulta": "¿Esto entraba en el alcance?", "cliente": "LAQ", "rol": "consultor", "canal": "ticket"}
SALIDA = {
    "tipo_consulta": "reclamo_funcionamiento",
    "clasificacion_preliminar": "retrabajo",
    "tema": "Saldo anterior en facturas",
    "terminos_busqueda": ["saldo anterior", "facturas"],
    "respuesta_sugerida": "Lo revisamos y te avisamos apenas tengamos novedades.",
    "requiere_repreguntar": False,
    "pregunta_al_cliente": None,
    "confianza": 0.85,
}


def campos_con_error(datos: dict, modelo=Salida) -> set[str]:
    with pytest.raises(ValidationError) as exc:
        modelo.model_validate(datos)
    return {".".join(map(str, e["loc"])) for e in exc.value.errors()}


# --- Entrada ---

def test_entrada_valida():
    assert Entrada.model_validate(ENTRADA).rol == Rol.consultor


@pytest.mark.parametrize("cambio, campo", [
    ({"cliente": "laq"}, "cliente"),          # patrón: 3 mayúsculas o dígitos
    ({"cliente": "LAQX"}, "cliente"),
    ({"consulta": "hola"}, "consulta"),        # largo mínimo
    ({"rol": "admin"}, "rol"),                 # Enum
    ({"canal": "telefono"}, "canal"),          # Enum
])
def test_entrada_invalida_indica_el_campo(cambio, campo):
    assert campos_con_error({**ENTRADA, **cambio}, Entrada) == {campo}


# --- Salida ---

def test_salida_valida():
    assert Salida.model_validate(SALIDA).confianza == 0.85


@pytest.mark.parametrize("cambio, campo", [
    ({"tipo_consulta": "consulta_general"}, "tipo_consulta"),
    ({"confianza": 1.4}, "confianza"),
    ({"tema": "x"}, "tema"),
    ({"terminos_busqueda": []}, "terminos_busqueda"),
    ({"terminos_busqueda": ["a", "b", "c", "d", "e", "f"]}, "terminos_busqueda"),
    ({"respuesta_sugerida": "Ok."}, "respuesta_sugerida"),
])
def test_reglas_de_campo(cambio, campo):
    assert campos_con_error({**SALIDA, **cambio}) == {campo}


def test_fuera_de_tema_exige_no_aplica():
    datos = {**SALIDA, "tipo_consulta": "fuera_de_tema", "clasificacion_preliminar": "indeterminada"}
    assert campos_con_error(datos) == {"clasificacion_preliminar"}


def test_no_aplica_solo_para_fuera_de_tema():
    datos = {**SALIDA, "clasificacion_preliminar": "no_aplica"}
    assert campos_con_error(datos) == {"clasificacion_preliminar"}


def test_confianza_baja_no_puede_afirmar_retrabajo():
    datos = {**SALIDA, "confianza": 0.4, "requiere_repreguntar": True, "pregunta_al_cliente": "¿Qué factura es?"}
    assert campos_con_error(datos) == {"confianza"}


def test_confianza_baja_exige_repreguntar():
    datos = {**SALIDA, "clasificacion_preliminar": "indeterminada", "confianza": 0.4}
    assert campos_con_error(datos) == {"confianza"}


def test_repreguntar_exige_pregunta():
    datos = {**SALIDA, "requiere_repreguntar": True, "pregunta_al_cliente": ""}
    assert campos_con_error(datos) == {"pregunta_al_cliente"}


def test_fuera_de_tema_con_confianza_baja_no_exige_repreguntar():
    datos = {**SALIDA, "tipo_consulta": "fuera_de_tema", "clasificacion_preliminar": "no_aplica", "confianza": 0.3}
    assert Salida.model_validate(datos).requiere_repreguntar is False


def test_vista_cliente_oculta_clasificacion_interna():
    salida = Salida.model_validate(SALIDA)
    vista = salida.para_rol(Rol.cliente)
    assert "clasificacion_preliminar" not in vista and "confianza" not in vista
    assert "clasificacion_preliminar" in salida.para_rol(Rol.consultor)
