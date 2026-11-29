"""Búsqueda híbrida con permisos: vectorial (ChromaDB) + BM25, fusionadas por Reciprocal Rank Fusion.

El filtro por rol va en la consulta a la base (`where`), tanto en la búsqueda vectorial como al
traer el corpus de BM25. Un fragmento que el rol no puede leer nunca sale de Chroma, así que no
puede aparecer en los resultados ni llegar al prompt.

Uso:
    python -m src.rag.busqueda --consulta "DEV-142" --rol cliente --modo hibrida
"""

import argparse
import json
import re
import sys
import unicodedata

from pydantic import BaseModel
from rank_bm25 import BM25Okapi

from src.contratos import Usuario
from src.rag.embeddings import Embebedor, crear_embebedor
from src.rag.fragmentar import CONFIG_POR_DEFECTO
from src.rag.indice import abrir_coleccion

MODOS = ("hibrida", "vectorial", "bm25")
RRF_K = 60  # constante habitual de Reciprocal Rank Fusion
STOPWORDS = set(
    "a al algo con como cual de del el ella en entre era es esa ese esta este esto fue la las le lo los "
    "mas me mi mis muy no nos o para pero por que se si sin sobre su sus te tiene un una uno y ya".split()
)


class FragmentoRecuperado(BaseModel):
    documento: str
    fragmento_id: str
    seccion: str
    titulo: str
    texto: str
    puntaje: float


def filtro_rol(usuario: Usuario) -> dict:
    """Solo fragmentos del cliente del usuario que su rol puede leer."""
    return {"$and": [{"cliente": usuario.cliente}, {f"lee_{usuario.rol.value}": True}]}


def tokenizar(texto: str) -> list[str]:
    """Minúsculas, sin tildes, sin palabras vacías. Conserva códigos con guion (rep-cob-07) y sus partes."""
    plano = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    tokens = []
    for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", plano):
        if t in STOPWORDS:
            continue
        tokens.append(t)
        if "-" in t:
            tokens.extend(p for p in t.split("-") if p not in STOPWORDS)
    return tokens


def _a_fragmento(doc: str, meta: dict, puntaje: float) -> FragmentoRecuperado:
    return FragmentoRecuperado(
        documento=meta["documento"], fragmento_id=meta["fragmento_id"], seccion=meta["seccion"],
        titulo=meta["titulo"], texto=doc, puntaje=round(puntaje, 6),
    )


def _vectorial(coleccion, consulta: str, filtro: dict, n: int, embebedor: Embebedor) -> list[FragmentoRecuperado]:
    vector = embebedor.embeber([consulta], tarea="consulta")[0]
    r = coleccion.query(query_embeddings=[vector], n_results=n, where=filtro,
                        include=["documents", "metadatas", "distances"])
    return [_a_fragmento(d, m, 1 - dist) for d, m, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])]


def _bm25(coleccion, consulta: str, filtro: dict, n: int) -> list[FragmentoRecuperado]:
    corpus = coleccion.get(where=filtro, include=["documents", "metadatas"])
    if not corpus["ids"]:
        return []
    bm25 = BM25Okapi([tokenizar(d) for d in corpus["documents"]])
    puntajes = bm25.get_scores(tokenizar(consulta))
    orden = sorted(range(len(puntajes)), key=lambda i: puntajes[i], reverse=True)
    return [_a_fragmento(corpus["documents"][i], corpus["metadatas"][i], float(puntajes[i]))
            for i in orden[:n] if puntajes[i] > 0]


def fusionar_rrf(*rankings: list[FragmentoRecuperado]) -> list[FragmentoRecuperado]:
    puntos: dict[str, float] = {}
    por_id: dict[str, FragmentoRecuperado] = {}
    for ranking in rankings:
        for pos, f in enumerate(ranking, start=1):
            puntos[f.fragmento_id] = puntos.get(f.fragmento_id, 0.0) + 1.0 / (RRF_K + pos)
            por_id.setdefault(f.fragmento_id, f)
    orden = sorted(puntos, key=puntos.get, reverse=True)
    return [por_id[i].model_copy(update={"puntaje": round(puntos[i], 6)}) for i in orden]


def buscar(consulta: str, usuario: Usuario, k: int = 4, modo: str = "hibrida", coleccion=None,
           embebedor: Embebedor | None = None, config: str = CONFIG_POR_DEFECTO) -> list[FragmentoRecuperado]:
    """Devuelve hasta k fragmentos que el usuario puede leer, del más al menos relevante."""
    if modo not in MODOS:
        raise ValueError(f"Modo desconocido: {modo!r}. Opciones: {', '.join(MODOS)}.")
    coleccion = coleccion or abrir_coleccion(usuario.cliente, config)
    filtro = filtro_rol(usuario)
    candidatos = max(k * 3, 10)
    if modo == "bm25":
        return _bm25(coleccion, consulta, filtro, k)
    embebedor = embebedor or crear_embebedor()
    vectorial = _vectorial(coleccion, consulta, filtro, candidatos, embebedor)
    if modo == "vectorial":
        return vectorial[:k]
    return fusionar_rrf(vectorial, _bm25(coleccion, consulta, filtro, candidatos))[:k]


def main(argv: list[str] | None = None) -> int:
    import logging

    from dotenv import load_dotenv

    load_dotenv()
    for ruidoso in ("google_genai", "httpx", "httpx2", "chromadb"):
        logging.getLogger(ruidoso).setLevel(logging.ERROR)
    parser = argparse.ArgumentParser(description="Busca fragmentos con permisos por rol.")
    parser.add_argument("--consulta", required=True)
    parser.add_argument("--rol", default="consultor")
    parser.add_argument("--cliente", default="LAQ")
    parser.add_argument("--modo", default="hibrida", choices=MODOS)
    parser.add_argument("--config", default=CONFIG_POR_DEFECTO)
    parser.add_argument("-k", type=int, default=4)
    args = parser.parse_args(argv)
    usuario = Usuario(rol=args.rol, cliente=args.cliente)
    resultados = buscar(args.consulta, usuario, args.k, args.modo, config=args.config)
    print(json.dumps([r.model_dump() for r in resultados], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
