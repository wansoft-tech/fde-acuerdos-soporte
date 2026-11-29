"""Embeddings: Gemini para el uso real y un embebedor simulado para las pruebas sin red."""

import hashlib
import json
import math
import os
import re
import unicodedata
from pathlib import Path
from typing import Protocol

RAIZ = Path(__file__).resolve().parent.parent.parent
CACHE_POR_DEFECTO = RAIZ / ".cache" / "embeddings.json"


class Embebedor(Protocol):
    nombre: str

    def embeber(self, textos: list[str], tarea: str) -> list[list[float]]:
        """tarea: 'documento' al ingerir, 'consulta' al buscar."""
        ...


class EmbebedorGemini:
    """gemini-embedding-001 con caché en disco: el mismo texto no se embebe dos veces."""

    TAREAS = {"documento": "RETRIEVAL_DOCUMENT", "consulta": "RETRIEVAL_QUERY"}

    def __init__(self, modelo: str = "gemini-embedding-001", dimension: int = 768,
                 ruta_cache: Path | None = CACHE_POR_DEFECTO, api_key: str | None = None):
        from google import genai
        from google.genai import types

        from src.contratos import TipoError
        from src.proveedores import ErrorProveedor

        clave = api_key or os.environ.get("GEMINI_API_KEY")
        if not clave:
            raise ErrorProveedor(TipoError.clave_invalida, "Falta GEMINI_API_KEY en el entorno o en el .env.")
        self.modelo, self.dimension = modelo, dimension
        self.nombre = f"{modelo}-{dimension}"
        self._types = types
        self._cliente = genai.Client(api_key=clave)
        self._ruta_cache = ruta_cache
        self._cache: dict[str, list[float]] = {}
        if ruta_cache and ruta_cache.exists():
            self._cache = json.loads(ruta_cache.read_text(encoding="utf-8"))

    def _clave(self, texto: str, tarea: str) -> str:
        return hashlib.sha256(f"{self.nombre}|{tarea}|{texto}".encode()).hexdigest()

    def embeber(self, textos: list[str], tarea: str) -> list[list[float]]:
        from src.proveedores import traducir_error_gemini

        faltan = [t for t in dict.fromkeys(textos) if self._clave(t, tarea) not in self._cache]
        for i in range(0, len(faltan), 100):  # la API acepta lotes
            lote = faltan[i : i + 100]
            try:
                r = self._cliente.models.embed_content(
                    model=self.modelo,
                    contents=lote,
                    config=self._types.EmbedContentConfig(
                        task_type=self.TAREAS[tarea], output_dimensionality=self.dimension
                    ),
                )
            except Exception as exc:
                raise traducir_error_gemini(exc) from exc
            for texto, emb in zip(lote, r.embeddings):
                self._cache[self._clave(texto, tarea)] = _normalizar(emb.values)
        if faltan and self._ruta_cache:
            self._ruta_cache.parent.mkdir(parents=True, exist_ok=True)
            self._ruta_cache.write_text(json.dumps(self._cache), encoding="utf-8")
        return [self._cache[self._clave(t, tarea)] for t in textos]


class EmbebedorSimulado:
    """Bolsa de palabras con hashing, determinística. Solo para pruebas: no entiende sinónimos."""

    nombre = "simulado-256"

    def __init__(self, dimension: int = 256):
        self.dimension = dimension

    def embeber(self, textos: list[str], tarea: str) -> list[list[float]]:
        vectores = []
        for texto in textos:
            v = [0.0] * self.dimension
            plano = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
            for palabra in re.findall(r"[a-z0-9]+", plano):
                h = int(hashlib.md5(palabra.encode()).hexdigest(), 16)
                v[h % self.dimension] += 1.0
            vectores.append(_normalizar(v))
        return vectores


def _normalizar(v) -> list[float]:
    norma = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norma for x in v]


def crear_embebedor(nombre: str | None = None) -> Embebedor:
    nombre = (nombre or os.environ.get("EMBEBEDOR", "gemini")).lower()
    if nombre == "gemini":
        return EmbebedorGemini()
    if nombre == "simulado":
        return EmbebedorSimulado()
    raise ValueError(f"Embebedor desconocido: {nombre!r}. Opciones: gemini, simulado.")
