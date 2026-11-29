"""Respuesta con fuentes: busca con permisos, le pasa al modelo solo lo recuperado y verifica las citas.

Si no hay evidencia suficiente, devuelve requiere_humano = true en vez de inventar.

Uso:
    python -m src.rag.responder --consulta "¿El reporte de cobranzas por vendedor estaba en el alcance?" --rol consultor
"""

import argparse
import json
import logging
import re
import sys
import time

from pydantic import ValidationError

from src.contratos import (
    Entrada,
    ErrorCampo,
    Evidencia,
    Fuente,
    Medicion,
    Respuesta,
    Rol,
    Salida,
    SalidaConCitas,
    TipoError,
    Usuario,
)
from src.fuga import detectar_fuga
from src.motor import cerrar_medicion, describir_errores, ejecutar_con_reintento
from src.prompts import PROMPT_RAG, armar_prompt_rag
from src.proveedores import Proveedor, RespuestaLLM, crear_proveedor
from src.rag.busqueda import FragmentoRecuperado, buscar
from src.rag.embeddings import Embebedor
from src.rag.fragmentar import CONFIG_POR_DEFECTO

log = logging.getLogger("rag")

SIN_EVIDENCIA = "No encontré un acuerdo sobre esto en los documentos. Lo deriva un consultor."


def _normalizar(texto: str) -> str:
    texto = texto.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return re.sub(r"\s+", " ", texto).strip().lower()


def validar_con_citas(respuesta: RespuestaLLM, entrada: Entrada, fragmentos: list[FragmentoRecuperado]):
    """Valida la Salida, que cada cita sea textual de un fragmento recuperado y que no haya fuga."""
    if not respuesta.texto:
        return None, [ErrorCampo(campo="(respuesta)", error="el proveedor no devolvió texto", tipo="respuesta_vacia")]
    try:
        salida = SalidaConCitas.model_validate_json(respuesta.texto)
    except ValidationError as exc:
        return None, describir_errores(exc)

    errores = []
    por_id = {f.fragmento_id: f for f in fragmentos}
    if salida.evidencia != Evidencia.ninguna and not salida.citas:
        errores.append(ErrorCampo(campo="citas", error="con evidencia completa o parcial hace falta al menos una cita",
                                  tipo="cita_faltante"))
    for i, cita in enumerate(salida.citas):
        fragmento = por_id.get(cita.fragmento_id)
        if fragmento is None:
            errores.append(ErrorCampo(campo=f"citas.{i}.fragmento_id",
                                      error="el fragmento citado no está entre los recuperados",
                                      tipo="cita_fragmento_inexistente"))
        elif _normalizar(cita.cita_literal) not in _normalizar(fragmento.texto):
            errores.append(ErrorCampo(campo=f"citas.{i}.cita_literal",
                                      error="la cita no aparece textual en el fragmento; copiala sin cambios",
                                      tipo="cita_no_textual"))
    if entrada.rol == Rol.cliente:
        for campo in ("respuesta_sugerida", "pregunta_al_cliente", "tema"):
            if detectar_fuga(getattr(salida, campo) or "", entrada.notas_internas):
                errores.append(ErrorCampo(campo=campo, tipo="fuga_informacion_interna",
                                          error="menciona información interna del ticket; quien pregunta es el cliente"))
    return (None, errores) if errores else (salida, [])


def responder(entrada: Entrada | dict, proveedor: Proveedor | None = None, k: int = 4, coleccion=None,
              embebedor: Embebedor | None = None, config: str = CONFIG_POR_DEFECTO) -> Respuesta:
    """Recibe la Entrada de la PE2 y devuelve la Salida más las fuentes. Nunca lanza excepciones."""
    inicio = time.perf_counter()
    proveedor = proveedor or crear_proveedor()
    medicion = Medicion(proveedor=proveedor.nombre, modelo=proveedor.modelo)

    try:
        entrada = entrada if isinstance(entrada, Entrada) else Entrada.model_validate(entrada)
    except ValidationError as exc:
        return Respuesta(ok=False, error=TipoError.entrada_invalida, errores_campos=describir_errores(exc),
                         motivo="entrada inválida", medicion=cerrar_medicion(medicion, proveedor.modelo, inicio))

    usuario = Usuario(rol=entrada.rol, cliente=entrada.cliente)
    fragmentos = buscar(entrada.consulta, usuario, k=k, coleccion=coleccion, embebedor=embebedor, config=config)
    prompt = armar_prompt_rag(entrada, fragmentos, incluir_notas=entrada.rol == Rol.consultor)
    ej = ejecutar_con_reintento(proveedor, PROMPT_RAG, prompt, SalidaConCitas,
                                lambda r: validar_con_citas(r, entrada, fragmentos), medicion)
    recuperados = [f.fragmento_id for f in fragmentos]
    if ej.objeto is None:
        return Respuesta(ok=False, error=ej.error, detalle=ej.detalle, errores_campos=ej.errores,
                         motivo="la salida del modelo no se pudo validar", fragmentos_recuperados=recuperados,
                         medicion=cerrar_medicion(medicion, proveedor.modelo, inicio))

    con_citas: SalidaConCitas = ej.objeto
    por_id = {f.fragmento_id: f for f in fragmentos}
    fuentes = [
        Fuente(documento=por_id[c.fragmento_id].documento, titulo=por_id[c.fragmento_id].titulo,
               seccion=por_id[c.fragmento_id].seccion, fragmento_id=c.fragmento_id, cita=c.cita_literal)
        for c in con_citas.citas
    ]
    salida = Salida.model_validate(con_citas.model_dump(exclude={"evidencia", "citas"}))

    evidencia = con_citas.evidencia if fragmentos and fuentes else Evidencia.ninguna
    motivo = None
    if evidencia == Evidencia.ninguna:
        motivo = "no se recuperó ningún fragmento" if not fragmentos else "los fragmentos recuperados no responden la consulta"
        salida = salida.model_copy(update={"respuesta_sugerida": SIN_EVIDENCIA})
        fuentes = []
    elif evidencia == Evidencia.parcial:
        motivo = "los documentos responden solo una parte de la consulta"
    return Respuesta(ok=True, salida=salida, fuentes=fuentes, requiere_humano=evidencia != Evidencia.completa,
                     evidencia=evidencia, motivo=motivo, fragmentos_recuperados=recuperados,
                     medicion=cerrar_medicion(medicion, proveedor.modelo, inicio))


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    for ruidoso in ("google_genai", "httpx", "httpx2", "chromadb"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description="Responde una consulta con los documentos del cliente.")
    parser.add_argument("--consulta", required=True)
    parser.add_argument("--cliente", default="LAQ")
    parser.add_argument("--rol", default="consultor")
    parser.add_argument("--canal", default="ticket")
    parser.add_argument("--proveedor", default=None)
    parser.add_argument("--config", default=CONFIG_POR_DEFECTO)
    args = parser.parse_args(argv)
    entrada = {"consulta": args.consulta, "cliente": args.cliente, "rol": args.rol, "canal": args.canal}
    r = responder(entrada, crear_proveedor(args.proveedor), config=args.config)
    datos = r.model_dump(mode="json")
    if r.ok and r.salida:
        datos["vista_para_quien_pregunta"] = r.salida.para_rol(Rol(args.rol))
    print(json.dumps(datos, ensure_ascii=False, indent=2))
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
