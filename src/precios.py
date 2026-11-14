"""Precios publicados en USD por millón de tokens (tarifa estándar paga).

Consultados el 14/11/2026. Antes de informar costos, verificalos en las páginas oficiales:
- Gemini: https://ai.google.dev/gemini-api/docs/pricing (los tokens de razonamiento se cobran como salida)
- OpenAI: https://openai.com/index/introducing-gpt-5-4-mini-and-nano/

En el nivel gratuito de Gemini el cargo real es 0; el motor informa igual el costo con la tarifa
paga para poder comparar contra la meta y estimar el costo en producción.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Precio:
    entrada: float
    salida: float


PRECIOS_USD_POR_MILLON: dict[str, Precio] = {
    "gemini-3.5-flash-lite": Precio(entrada=0.30, salida=2.50),
    "gpt-5.4-nano": Precio(entrada=0.20, salida=1.25),
    "simulado": Precio(entrada=0.0, salida=0.0),
}


class ModeloSinPrecio(ValueError):
    pass


def precio_de(modelo: str) -> Precio:
    if modelo not in PRECIOS_USD_POR_MILLON:
        raise ModeloSinPrecio(
            f"El modelo {modelo!r} no está en la tabla de precios (src/precios.py). "
            "Agregalo con su precio publicado antes de usarlo."
        )
    return PRECIOS_USD_POR_MILLON[modelo]


def costo_usd(modelo: str, tokens_entrada: int, tokens_salida: int, tokens_razonamiento: int = 0) -> float:
    precio = precio_de(modelo)
    total = tokens_entrada * precio.entrada + (tokens_salida + tokens_razonamiento) * precio.salida
    return round(total / 1_000_000, 8)
