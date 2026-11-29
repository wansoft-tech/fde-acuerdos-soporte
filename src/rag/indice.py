"""Acceso a ChromaDB: una colección por cliente y por configuración de fragmentado."""

from pathlib import Path

import chromadb
from chromadb.config import Settings

RAIZ = Path(__file__).resolve().parent.parent.parent
RUTA_CHROMA = RAIZ / ".chroma"


def cliente_chroma(ruta: Path | None = None):
    return chromadb.PersistentClient(path=str(ruta or RUTA_CHROMA), settings=Settings(anonymized_telemetry=False))


def nombre_coleccion(cliente: str, config: str) -> str:
    return f"{cliente.lower()}_{config}"


def abrir_coleccion(cliente: str, config: str, ruta: Path | None = None):
    """Abre una colección ya ingerida. Los embeddings los calcula el código, no Chroma."""
    return cliente_chroma(ruta).get_collection(nombre_coleccion(cliente, config), embedding_function=None)
