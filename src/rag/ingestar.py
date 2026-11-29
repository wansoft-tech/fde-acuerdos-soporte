"""Ingesta: lee los documentos, los limpia, los fragmenta y los guarda en ChromaDB con sus metadatos.

Uso (un solo comando, las dos configuraciones de fragmentado):
    python -m src.rag.ingestar
    python -m src.rag.ingestar --carpeta docs_cliente/LAQ --config seccion_600
"""

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from src.rag.documentos import leer_carpeta
from src.rag.embeddings import Embebedor, crear_embebedor
from src.rag.fragmentar import CONFIGS, fragmentar
from src.rag.indice import RAIZ, cliente_chroma, nombre_coleccion

CARPETA_POR_DEFECTO = RAIZ / "docs_cliente" / "LAQ"


def ingestar(carpeta: Path = CARPETA_POR_DEFECTO, config: str = "seccion_600",
             embebedor: Embebedor | None = None, ruta_chroma: Path | None = None):
    """Recibe la carpeta de documentos y devuelve la colección de ChromaDB.

    El código del cliente es el nombre de la carpeta (docs_cliente/LAQ → LAQ): cada cliente tiene
    su colección. La colección se rehace entera para que no queden fragmentos viejos.
    """
    carpeta = Path(carpeta)
    cliente = carpeta.name.upper()
    embebedor = embebedor or crear_embebedor()
    documentos = leer_carpeta(carpeta)
    fragmentos = [f for doc in documentos for f in fragmentar(doc, CONFIGS[config], cliente)]

    chroma = cliente_chroma(ruta_chroma)
    nombre = nombre_coleccion(cliente, config)
    if nombre in [c.name for c in chroma.list_collections()]:
        chroma.delete_collection(nombre)
    coleccion = chroma.create_collection(
        nombre,
        embedding_function=None,
        metadata={"hnsw:space": "cosine", "cliente": cliente, "config": config, "embebedor": embebedor.nombre},
    )
    vectores = embebedor.embeber([f.texto for f in fragmentos], tarea="documento")
    coleccion.add(
        ids=[f.id for f in fragmentos],
        documents=[f.texto for f in fragmentos],
        metadatas=[f.metadatos for f in fragmentos],
        embeddings=vectores,
    )
    return coleccion


def resumen(coleccion) -> str:
    datos = coleccion.get(include=["metadatas"])
    metas = datos["metadatas"]
    por_doc = Counter(m["documento"] for m in metas)
    roles = {m["documento"]: m["roles"] for m in metas}
    lineas = [f"Colección {coleccion.name}: {len(metas)} fragmentos de {len(por_doc)} documentos "
              f"({coleccion.metadata.get('embebedor')})"]
    for doc in sorted(por_doc):
        lineas.append(f"  {doc:<40} {por_doc[doc]:>3} fragmentos  roles: {roles[doc]}")
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.WARNING)
    for ruidoso in ("google_genai", "httpx", "httpx2", "chromadb"):
        logging.getLogger(ruidoso).setLevel(logging.ERROR)

    parser = argparse.ArgumentParser(description="Ingiere los documentos del cliente en ChromaDB.")
    parser.add_argument("--carpeta", default=str(CARPETA_POR_DEFECTO))
    parser.add_argument("--config", default="todas", help="seccion_600 | fijo_250 | todas")
    parser.add_argument("--embebedor", default=None, help="gemini | simulado")
    args = parser.parse_args(argv)

    configs = list(CONFIGS) if args.config == "todas" else [args.config]
    embebedor = crear_embebedor(args.embebedor)
    documentos = leer_carpeta(Path(args.carpeta))
    print(f"Documentos leídos de {args.carpeta}: {len(documentos)}")
    ultima = None
    for config in configs:
        ultima = ingestar(Path(args.carpeta), config, embebedor)
        print(resumen(ultima))
    ejemplo = ultima.get(limit=1, include=["metadatas", "documents"])
    print("\nEjemplo de fragmento:")
    print(json.dumps({"id": ejemplo["ids"][0], "metadatos": ejemplo["metadatas"][0],
                      "texto": ejemplo["documents"][0]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
