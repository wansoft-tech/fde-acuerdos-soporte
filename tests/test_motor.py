import json

import pytest

from src.contratos import TipoError
from src.motor import procesar_consulta
from src.precios import costo_usd
from src.proveedores import ErrorProveedor, ProveedorSimulado

ENTRADA = {
    "consulta": "Desde la actualización las facturas no muestran el saldo anterior.",
    "cliente": "LAQ",
    "rol": "consultor",
    "canal": "mail",
    "notas_internas": "Nota interna: lleva 6 horas. Criterio TARIFA-B7.",
}
VALIDA = {
    "tipo_consulta": "reclamo_funcionamiento",
    "clasificacion_preliminar": "retrabajo",
    "tema": "Saldo anterior en facturas",
    "terminos_busqueda": ["saldo anterior", "facturas"],
    "respuesta_sugerida": "Lo revisamos y te avisamos apenas tengamos novedades.",
    "requiere_repreguntar": False,
    "pregunta_al_cliente": None,
    "confianza": 0.85,
}


def js(datos: dict) -> str:
    return json.dumps(datos, ensure_ascii=False)


def test_respuesta_valida_al_primer_intento():
    prov = ProveedorSimulado([js(VALIDA)], tokens_entrada=500, tokens_salida=100)
    r = procesar_consulta(ENTRADA, prov)
    assert r.ok and r.medicion.intentos == 1
    assert (r.medicion.tokens_entrada, r.medicion.tokens_salida) == (500, 100)
    assert r.medicion.latencia_ms >= r.medicion.latencia_ultimo_intento_ms >= 0


def test_reintenta_una_vez_y_suma_tokens():
    invalida = js({**VALIDA, "confianza": 1.4})
    prov = ProveedorSimulado([invalida, js(VALIDA)], tokens_entrada=500, tokens_salida=100)
    r = procesar_consulta(ENTRADA, prov)
    assert r.ok and r.medicion.intentos == 2
    assert r.medicion.tokens_entrada == 1000
    # El segundo prompt le dice al modelo qué campo falló
    assert "confianza" in prov.prompts[1][1] and "no pasó la validación" in prov.prompts[1][1]


def test_dos_fallos_devuelven_error_estructurado_con_el_campo():
    invalida = js({**VALIDA, "tipo_consulta": "consulta_general"})
    r = procesar_consulta(ENTRADA, ProveedorSimulado([invalida, invalida]))
    assert not r.ok and r.error == TipoError.salida_invalida
    assert r.medicion.intentos == 2
    assert [e.campo for e in r.errores_campos] == ["tipo_consulta"]


def test_json_roto_y_respuesta_vacia():
    r = procesar_consulta(ENTRADA, ProveedorSimulado(["{no es json", None]))
    assert r.error == TipoError.salida_invalida
    assert r.errores_campos[0].tipo == "respuesta_vacia"


def test_entrada_invalida_no_llama_al_modelo():
    prov = ProveedorSimulado([js(VALIDA)])
    r = procesar_consulta({**ENTRADA, "cliente": "laq"}, prov)
    assert r.error == TipoError.entrada_invalida and r.errores_campos[0].campo == "cliente"
    assert prov.prompts == [] and r.medicion.intentos == 0


@pytest.mark.parametrize("tipo", [TipoError.limite_de_uso, TipoError.sin_conexion, TipoError.clave_invalida])
def test_errores_de_api(tipo):
    r = procesar_consulta(ENTRADA, ProveedorSimulado([ErrorProveedor(tipo, "detalle")]))
    assert not r.ok and r.error == tipo and r.detalle == "detalle"


def test_el_cliente_no_le_manda_notas_internas_al_modelo():
    prov = ProveedorSimulado([js(VALIDA)])
    procesar_consulta({**ENTRADA, "rol": "cliente"}, prov)
    assert "TARIFA-B7" not in prov.prompts[0][1]


def test_el_consultor_si_recibe_las_notas():
    prov = ProveedorSimulado([js(VALIDA)])
    procesar_consulta(ENTRADA, prov)
    assert "TARIFA-B7" in prov.prompts[0][1]


def test_control_de_salida_bloquea_fuga_al_cliente():
    fuga = js({**VALIDA, "respuesta_sugerida": "El arreglo lleva 6 horas según TARIFA-B7."})
    prov = ProveedorSimulado([fuga, fuga])
    r = procesar_consulta({**ENTRADA, "rol": "cliente"}, prov, filtrar_por_rol=False)
    assert not r.ok and r.error == TipoError.fuga_informacion
    assert r.fugas_bloqueadas == 2
    # La corrección nombra el campo pero no repite el dato interno
    correccion = prov.prompts[1][1].split("no pasó la validación")[1]
    assert "respuesta_sugerida" in correccion and "TARIFA-B7" not in correccion


def test_consultor_puede_ver_datos_internos():
    con_horas = js({**VALIDA, "respuesta_sugerida": "Según la nota lleva 6 horas de desarrollo."})
    assert procesar_consulta(ENTRADA, ProveedorSimulado([con_horas])).ok


def test_costo_con_razonamiento():
    # 1000 de entrada a 0,30 y (200 + 300) de salida a 2,50 por millón
    assert costo_usd("gemini-3.5-flash-lite", 1000, 200, 300) == pytest.approx(0.00155)
