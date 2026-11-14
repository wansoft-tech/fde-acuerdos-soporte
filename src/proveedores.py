"""Proveedores de LLM detrás de una misma interfaz.

El motor solo conoce `Proveedor.generar`. Cambiar de Gemini a OpenAI es cambiar la variable
PROVEEDOR del .env; el resto del código no se toca.
"""

import json
import os
from dataclasses import dataclass, field
from typing import Callable, Protocol, Union

from pydantic import BaseModel

from src.contratos import TipoError
from src.precios import precio_de


@dataclass
class RespuestaLLM:
    texto: str | None
    tokens_entrada: int
    tokens_salida: int
    tokens_razonamiento: int = 0


class ErrorProveedor(Exception):
    """Error de la API traducido a un tipo que el motor sabe informar."""

    def __init__(self, tipo: TipoError, detalle: str):
        super().__init__(detalle)
        self.tipo = tipo
        self.detalle = detalle


class Proveedor(Protocol):
    nombre: str
    modelo: str

    def generar(self, sistema: str, usuario: str, esquema: type[BaseModel]) -> RespuestaLLM: ...


def _es_error_de_red(exc: Exception) -> bool:
    # Los SDK usan httpx o httpx2; se reconoce el error por su jerarquía, no por el paquete.
    nombres = {clase.__name__ for clase in type(exc).__mro__}
    return bool(nombres & {"TransportError", "TimeoutException", "ConnectionError", "TimeoutError"})


# --- Gemini ------------------------------------------------------------------------------


def traducir_error_gemini(exc: Exception) -> ErrorProveedor:
    from google.genai import errors

    if isinstance(exc, errors.APIError):
        codigo = getattr(exc, "code", None)
        mensaje = str(exc)
        if codigo == 429:
            return ErrorProveedor(TipoError.limite_de_uso, "Se alcanzó el límite de uso de la API. Esperá y reintentá.")
        if codigo in (401, 403) or "API key not valid" in mensaje:
            return ErrorProveedor(TipoError.clave_invalida, "La clave de la API no es válida o no tiene permiso.")
        if codigo == 404:
            return ErrorProveedor(TipoError.modelo_no_disponible, "El modelo pedido no existe o no está habilitado.")
        if isinstance(exc, errors.ServerError):
            return ErrorProveedor(TipoError.error_proveedor, f"El proveedor falló ({codigo}). Reintentá más tarde.")
        return ErrorProveedor(TipoError.error_proveedor, f"La API rechazó el pedido ({codigo}).")
    if _es_error_de_red(exc):
        return ErrorProveedor(TipoError.sin_conexion, "No hay conexión con la API.")
    return ErrorProveedor(TipoError.error_proveedor, f"Error inesperado del proveedor: {type(exc).__name__}.")


class ProveedorGemini:
    nombre = "gemini"

    def __init__(self, modelo: str | None = None, api_key: str | None = None, timeout_s: int = 60):
        from google import genai
        from google.genai import types

        self.modelo = modelo or os.environ.get("GEMINI_MODELO", "gemini-3.5-flash-lite")
        precio_de(self.modelo)  # falla antes de gastar si el modelo no tiene precio cargado
        clave = api_key or os.environ.get("GEMINI_API_KEY")
        if not clave:
            raise ErrorProveedor(TipoError.clave_invalida, "Falta GEMINI_API_KEY en el entorno o en el .env.")
        self._types = types
        self._cliente = genai.Client(api_key=clave, http_options=types.HttpOptions(timeout=timeout_s * 1000))

    def generar(self, sistema: str, usuario: str, esquema: type[BaseModel]) -> RespuestaLLM:
        try:
            r = self._cliente.models.generate_content(
                model=self.modelo,
                contents=usuario,
                config=self._types.GenerateContentConfig(
                    system_instruction=sistema,
                    response_mime_type="application/json",
                    response_schema=esquema,
                    temperature=0.0,
                ),
            )
        except Exception as exc:  # se traduce a un tipo conocido; nada se oculta
            raise traducir_error_gemini(exc) from exc
        uso = r.usage_metadata
        return RespuestaLLM(
            texto=r.text,
            tokens_entrada=int(getattr(uso, "prompt_token_count", 0) or 0),
            tokens_salida=int(getattr(uso, "candidates_token_count", 0) or 0),
            tokens_razonamiento=int(getattr(uso, "thoughts_token_count", 0) or 0),
        )


# --- OpenAI ------------------------------------------------------------------------------


def traducir_error_openai(exc: Exception) -> ErrorProveedor:
    import openai

    if isinstance(exc, openai.RateLimitError):
        return ErrorProveedor(TipoError.limite_de_uso, "Se alcanzó el límite de uso o de saldo de la API.")
    if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return ErrorProveedor(TipoError.clave_invalida, "La clave de la API no es válida o no tiene permiso.")
    if isinstance(exc, openai.NotFoundError):
        return ErrorProveedor(TipoError.modelo_no_disponible, "El modelo pedido no existe o no está habilitado.")
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)) or _es_error_de_red(exc):
        return ErrorProveedor(TipoError.sin_conexion, "No hay conexión con la API.")
    if isinstance(exc, openai.APIStatusError):
        return ErrorProveedor(TipoError.error_proveedor, f"La API rechazó el pedido ({exc.status_code}).")
    return ErrorProveedor(TipoError.error_proveedor, f"Error inesperado del proveedor: {type(exc).__name__}.")


class ProveedorOpenAI:
    """Alternativa a Gemini. Pide JSON y le pasa el esquema en el prompt; Pydantic valida igual."""

    nombre = "openai"

    def __init__(self, modelo: str | None = None, api_key: str | None = None, timeout_s: int = 60):
        import openai

        self.modelo = modelo or os.environ.get("OPENAI_MODELO", "gpt-5.4-nano")
        precio_de(self.modelo)
        clave = api_key or os.environ.get("OPENAI_API_KEY")
        if not clave:
            raise ErrorProveedor(TipoError.clave_invalida, "Falta OPENAI_API_KEY en el entorno o en el .env.")
        self._cliente = openai.OpenAI(api_key=clave, timeout=timeout_s, max_retries=0)

    def generar(self, sistema: str, usuario: str, esquema: type[BaseModel]) -> RespuestaLLM:
        instrucciones = (
            f"{sistema}\nRespondé solo con un objeto JSON que cumpla este esquema:\n"
            f"{json.dumps(esquema.model_json_schema(), ensure_ascii=False)}"
        )
        try:
            r = self._cliente.chat.completions.create(
                model=self.modelo,
                messages=[{"role": "system", "content": instrucciones}, {"role": "user", "content": usuario}],
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            raise traducir_error_openai(exc) from exc
        uso = r.usage
        detalles = getattr(uso, "completion_tokens_details", None)
        razonamiento = int(getattr(detalles, "reasoning_tokens", 0) or 0)
        return RespuestaLLM(
            texto=r.choices[0].message.content,
            tokens_entrada=int(uso.prompt_tokens),
            # completion_tokens ya incluye el razonamiento: se separa para no cobrarlo dos veces
            tokens_salida=int(uso.completion_tokens) - razonamiento,
            tokens_razonamiento=razonamiento,
        )


# --- Simulado (pruebas y demo sin clave) --------------------------------------------------

Paso = Union[str, None, Exception, Callable[[str, str], str]]


@dataclass
class ProveedorSimulado:
    """Devuelve respuestas predefinidas en orden. Registra los prompts que recibe."""

    respuestas: list[Paso]
    nombre: str = "simulado"
    modelo: str = "simulado"
    tokens_entrada: int = 400
    tokens_salida: int = 120
    prompts: list[tuple[str, str]] = field(default_factory=list)

    def generar(self, sistema: str, usuario: str, esquema: type[BaseModel]) -> RespuestaLLM:
        self.prompts.append((sistema, usuario))
        paso = self.respuestas[min(len(self.prompts), len(self.respuestas)) - 1]
        if isinstance(paso, Exception):
            raise paso
        texto = paso(sistema, usuario) if callable(paso) else paso
        return RespuestaLLM(texto=texto, tokens_entrada=self.tokens_entrada, tokens_salida=self.tokens_salida)


RESPUESTA_DEMO = json.dumps(
    {
        "tipo_consulta": "pregunta_acuerdo",
        "clasificacion_preliminar": "indeterminada",
        "tema": "Alcance del reporte de cobranzas",
        "terminos_busqueda": ["reporte de cobranzas", "alcance", "vendedor"],
        "respuesta_sugerida": "Reviso lo acordado sobre el reporte de cobranzas y te confirmo si estaba incluido.",
        "requiere_repreguntar": False,
        "pregunta_al_cliente": None,
        "confianza": 0.8,
    },
    ensure_ascii=False,
)


def crear_proveedor(nombre: str | None = None) -> Proveedor:
    nombre = (nombre or os.environ.get("PROVEEDOR", "gemini")).lower()
    if nombre == "gemini":
        return ProveedorGemini()
    if nombre == "openai":
        return ProveedorOpenAI()
    if nombre == "simulado":
        return ProveedorSimulado([RESPUESTA_DEMO])
    if nombre == "simulado-invalido":
        # Demo del camino de error sin gastar: dos salidas inválidas seguidas.
        invalida = json.dumps(
            {**json.loads(RESPUESTA_DEMO), "tipo_consulta": "consulta_general", "confianza": 1.4},
            ensure_ascii=False,
        )
        return ProveedorSimulado([invalida, invalida])
    raise ValueError(f"Proveedor desconocido: {nombre!r}. Opciones: gemini, openai, simulado, simulado-invalido.")
