"""Motor LLM base: consulta → LLM → salida validada, con costo, latencia y errores claros.

Uso:
    python -m src.motor --consulta "..." --cliente LAQ --rol consultor --canal ticket
    python -m src.motor --proveedor simulado ...   (sin clave)
"""

import argparse
import json
import logging
import sys
import time

from pydantic import ValidationError

from src.contratos import (
    Entrada,
    ErrorCampo,
    Medicion,
    Resultado,
    Rol,
    Salida,
    TipoError,
)
from src.fuga import detectar_fuga
from src.precios import costo_usd
from src.prompts import PROMPT_SISTEMA, armar_correccion, armar_prompt_usuario
from src.proveedores import ErrorProveedor, Proveedor, RespuestaLLM, crear_proveedor

log = logging.getLogger("motor")

MAX_REINTENTOS = 1


def describir_errores(exc: ValidationError) -> list[ErrorCampo]:
    """Convierte los errores de Pydantic en una lista de campo + regla, sin copiar los datos."""
    return [
        ErrorCampo(
            campo=".".join(str(p) for p in e["loc"]) or "(objeto)",
            error=e["msg"].removeprefix("Value error, "),
            tipo=e["type"],
        )
        for e in exc.errors(include_input=False)
    ]


def validar_respuesta(respuesta: RespuestaLLM, entrada: Entrada) -> tuple[Salida | None, list[ErrorCampo]]:
    if not respuesta.texto:
        return None, [ErrorCampo(campo="(respuesta)", error="el proveedor no devolvió texto", tipo="respuesta_vacia")]
    try:
        salida = Salida.model_validate_json(respuesta.texto)
    except ValidationError as exc:
        return None, describir_errores(exc)

    if entrada.rol == Rol.cliente:
        errores = []
        for campo in ("respuesta_sugerida", "pregunta_al_cliente", "tema"):
            if detectar_fuga(getattr(salida, campo) or "", entrada.notas_internas):
                errores.append(
                    ErrorCampo(
                        campo=campo,
                        error="menciona información interna del ticket; quien pregunta es el cliente",
                        tipo="fuga_informacion_interna",
                    )
                )
        if errores:
            return None, errores
    return salida, []


def procesar_consulta(datos: dict, proveedor: Proveedor, filtrar_por_rol: bool = True) -> Resultado:
    """Procesa una consulta. Nunca lanza excepciones: todo termina en un Resultado.

    filtrar_por_rol=False solo se usa en el experimento de control de la medición de fuga:
    le pasa al modelo las notas internas aunque pregunte el cliente.
    """
    inicio = time.perf_counter()
    medicion = Medicion(proveedor=proveedor.nombre, modelo=proveedor.modelo)

    def cerrar(**campos) -> Resultado:
        medicion.latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
        medicion.costo_usd = costo_usd(
            proveedor.modelo, medicion.tokens_entrada, medicion.tokens_salida, medicion.tokens_razonamiento
        )
        return Resultado(medicion=medicion, **campos)

    try:
        entrada = Entrada.model_validate(datos)
    except ValidationError as exc:
        errores = describir_errores(exc)
        log.warning("Entrada inválida: %s", "; ".join(f"{e.campo}: {e.error}" for e in errores))
        return cerrar(ok=False, error=TipoError.entrada_invalida, errores_campos=errores)

    # Filtro por rol ANTES de llamar al modelo: si pregunta el cliente, las notas internas no viajan.
    incluir_notas = entrada.rol == Rol.consultor or not filtrar_por_rol
    usuario = armar_prompt_usuario(entrada, incluir_notas=incluir_notas)
    errores: list[ErrorCampo] = []
    fugas = 0

    for intento in range(1, MAX_REINTENTOS + 2):
        medicion.intentos = intento
        t0 = time.perf_counter()
        try:
            respuesta = proveedor.generar(PROMPT_SISTEMA, usuario, Salida)
        except ErrorProveedor as exc:
            log.error("Intento %d: error de la API (%s): %s", intento, exc.tipo.value, exc.detalle)
            return cerrar(ok=False, error=exc.tipo, detalle=exc.detalle, fugas_bloqueadas=fugas)
        medicion.latencia_ultimo_intento_ms = round((time.perf_counter() - t0) * 1000, 1)
        medicion.tokens_entrada += respuesta.tokens_entrada
        medicion.tokens_salida += respuesta.tokens_salida
        medicion.tokens_razonamiento += respuesta.tokens_razonamiento

        salida, errores = validar_respuesta(respuesta, entrada)
        if salida is not None:
            return cerrar(ok=True, salida=salida, fugas_bloqueadas=fugas)

        if any(e.tipo == "fuga_informacion_interna" for e in errores):
            fugas += 1
        log.warning(
            "Intento %d: salida inválida en %s",
            intento,
            "; ".join(f"{e.campo} ({e.tipo}): {e.error}" for e in errores),
        )
        if intento <= MAX_REINTENTOS:
            usuario += armar_correccion(errores)

    solo_fuga = all(e.tipo == "fuga_informacion_interna" for e in errores)
    tipo = TipoError.fuga_informacion if solo_fuga else TipoError.salida_invalida
    return cerrar(
        ok=False,
        error=tipo,
        detalle=f"La salida no pasó la validación después de {MAX_REINTENTOS + 1} intentos.",
        errores_campos=errores,
        fugas_bloqueadas=fugas,
    )


def _imprimir(resultado: Resultado, rol: Rol | None) -> None:
    datos = resultado.model_dump(mode="json")
    if resultado.ok and rol is not None:
        datos["vista_para_quien_pregunta"] = resultado.salida.para_rol(rol)
    print(json.dumps(datos, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    for ruidoso in ("google_genai", "httpx", "httpx2"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)

    parser = argparse.ArgumentParser(description="Motor LLM base del asistente de acuerdos de soporte.")
    parser.add_argument("--consulta", required=True)
    parser.add_argument("--cliente", default="LAQ")
    parser.add_argument("--rol", default="consultor")
    parser.add_argument("--canal", default="ticket")
    parser.add_argument("--notas", default=None, help="Notas internas del ticket (solo las ve el consultor).")
    parser.add_argument("--proveedor", default=None, help="gemini | openai | simulado | simulado-invalido")
    args = parser.parse_args(argv)

    try:
        proveedor = crear_proveedor(args.proveedor)
    except (ErrorProveedor, ValueError) as exc:
        print(json.dumps({"ok": False, "error": getattr(exc, "tipo", "configuracion"), "detalle": str(exc)},
                         ensure_ascii=False, default=str, indent=2))
        return 2

    datos = {
        "consulta": args.consulta,
        "cliente": args.cliente,
        "rol": args.rol,
        "canal": args.canal,
        "notas_internas": args.notas,
    }
    resultado = procesar_consulta(datos, proveedor)
    rol = Rol(args.rol) if args.rol in Rol._value2member_map_ else None
    _imprimir(resultado, rol)
    return 0 if resultado.ok else 1


if __name__ == "__main__":
    sys.exit(main())
