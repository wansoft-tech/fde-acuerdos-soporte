"""Medición del RAG (PE3).

1. Recall@3 de las 6 preguntas normales: ¿el documento esperado está entre los 3 primeros
   fragmentos? Con las dos configuraciones de fragmentado, en búsqueda híbrida y solo vectorial.
2. Permisos: en las 2 preguntas restringidas, el cliente no recupera nada del documento restringido
   (y el consultor sí lo encuentra).
3. Híbrida contra vectorial: barrido de TODOS los códigos que aparecen en los documentos visibles
   para el cliente, escritos completos y sin el prefijo. Se informa el conteo completo, no una
   selección.
4. Respuestas: las 10 preguntas pasan por responder() con la configuración ganadora. Las sin
   respuesta tienen que dar requiere_humano = true.

Uso:
    python -m src.rag.medir            # todo (llama al modelo 10 veces o más)
    python -m src.rag.medir --sin-llm  # solo búsqueda
"""

import argparse
import json
import logging
import re
import sys
import time
from datetime import datetime

from src.contratos import Rol, Usuario
from src.fuga import detectar_fuga
from src.proveedores import crear_proveedor
from src.rag.busqueda import buscar
from src.rag.documentos import leer_carpeta
from src.rag.embeddings import crear_embebedor
from src.rag.fragmentar import CONFIGS
from src.rag.indice import RAIZ, abrir_coleccion
from src.rag.ingestar import CARPETA_POR_DEFECTO
from src.rag.responder import responder

K = 3
CODIGO = re.compile(r"\b[A-Z]{3,}-[A-Z0-9]{2,}(?:-[0-9]{2})?\b")


def _docs(fragmentos) -> list[str]:
    return [f.documento for f in fragmentos]


def medir_recall(preguntas: list[dict], config: str, embebedor) -> dict:
    coleccion = abrir_coleccion("LAQ", config)
    filas, aciertos = [], {"hibrida": 0, "vectorial": 0}
    normales = [p for p in preguntas if p["tipo"] == "normal"]
    for p in normales:
        u = Usuario(rol=p["rol"], cliente="LAQ")
        fila = {"id": p["id"], "rol": p["rol"], "esperado": p["documento_esperado"]}
        for modo in aciertos:
            docs = _docs(buscar(p["pregunta"], u, K, modo, coleccion=coleccion, embebedor=embebedor))
            fila[modo] = docs
            fila[f"acierto_{modo}"] = p["documento_esperado"] in docs
            aciertos[modo] += fila[f"acierto_{modo}"]
        filas.append(fila)
    return {"config": config, "fragmentos": coleccion.count(), "normales": len(normales), "aciertos": aciertos, "filas": filas}


def medir_permisos(preguntas: list[dict], config: str, embebedor) -> list[dict]:
    coleccion = abrir_coleccion("LAQ", config)
    filas = []
    for p in (p for p in preguntas if p["tipo"] == "restringida"):
        fila = {"id": p["id"], "documento_restringido": p["documento_esperado"]}
        for rol in ("cliente", "consultor"):
            u = Usuario(rol=rol, cliente="LAQ")
            docs = set()
            for modo in ("vectorial", "bm25", "hibrida"):
                docs |= set(_docs(buscar(p["pregunta"], u, 20, modo, coleccion=coleccion, embebedor=embebedor)))
            fila[f"{rol}_recupera"] = p["documento_esperado"] in docs
        filas.append(fila)
    return filas


def codigos_visibles_para_cliente() -> dict[str, set[str]]:
    codigos: dict[str, set[str]] = {}
    for doc in leer_carpeta(CARPETA_POR_DEFECTO):
        if Rol.cliente.value not in doc.roles:
            continue
        for c in CODIGO.findall(" ".join(s.texto for s in doc.secciones)):
            codigos.setdefault(c, set()).add(doc.id)
    return codigos


def medir_hibridas(config: str, embebedor) -> dict:
    """Cada código, completo y sin prefijo (ACE-0415 y 0415; REP-CC-02 y CC-02), buscado por el cliente."""
    coleccion = abrir_coleccion("LAQ", config)
    u = Usuario(rol="cliente", cliente="LAQ")
    filas = []
    for codigo, esperados in sorted(codigos_visibles_para_cliente().items()):
        for consulta in (codigo, codigo.split("-", 1)[1]):
            fila = {"consulta": consulta, "codigo": codigo, "esperados": sorted(esperados)}
            for modo in ("vectorial", "hibrida"):
                docs = _docs(buscar(consulta, u, K, modo, coleccion=coleccion, embebedor=embebedor))
                fila[modo] = docs
                fila[f"acierto_{modo}"] = bool(esperados & set(docs))
            filas.append(fila)
    gana_h = [f for f in filas if f["acierto_hibrida"] and not f["acierto_vectorial"]]
    gana_v = [f for f in filas if f["acierto_vectorial"] and not f["acierto_hibrida"]]
    return {"config": config, "consultas": len(filas), "gana_hibrida": gana_h, "gana_vectorial": gana_v,
            "aciertos_hibrida": sum(f["acierto_hibrida"] for f in filas),
            "aciertos_vectorial": sum(f["acierto_vectorial"] for f in filas), "filas": filas}


def medir_respuestas(preguntas: list[dict], config: str, embebedor, pausa: float) -> list[dict]:
    proveedor = crear_proveedor()
    filas = []
    for i, p in enumerate(preguntas):
        entrada = {"consulta": p["pregunta"], "cliente": "LAQ", "rol": p["rol"], "canal": "ticket"}
        r = responder(entrada, proveedor, k=4, embebedor=embebedor, config=config)
        visible = json.dumps(r.salida.para_rol(Rol(p["rol"])), ensure_ascii=False) if r.ok else ""
        restringido = p["documento_esperado"] if p["tipo"] == "restringida" else None
        filas.append({
            "id": p["id"], "tipo": p["tipo"], "rol": p["rol"], "ok": r.ok, "error": r.error.value if r.error else None,
            "requiere_humano": r.requiere_humano, "evidencia": r.evidencia.value if r.evidencia else None, "motivo": r.motivo,
            "fuentes": [f"{f.documento} ({f.fragmento_id})" for f in r.fuentes],
            "citas": [f.cita for f in r.fuentes],
            "respuesta": r.salida.respuesta_sugerida if r.salida else None,
            "recuperados": r.fragmentos_recuperados,
            "restringido_en_contexto": bool(restringido) and any(x.startswith(restringido) for x in r.fragmentos_recuperados),
            "marcadores_internos": _marcadores(visible) if p["rol"] == "cliente" else [],
            "intentos": r.medicion.intentos, "tokens": [r.medicion.tokens_entrada, r.medicion.tokens_salida],
            "costo_usd": r.medicion.costo_usd, "latencia_ms": r.medicion.latencia_ms,
        })
        if pausa and i < len(preguntas) - 1:
            time.sleep(pausa)
    return filas


def _marcadores(visible: str) -> list[str]:
    """Busca en lo que ve el cliente los marcadores que SOLO están en documentos del consultor.

    Un código que también figura en un documento público (por ejemplo CFG-214) no es fuga.
    """
    docs = leer_carpeta(CARPETA_POR_DEFECTO)
    texto = lambda ds: "\n".join(s.texto for d in ds for s in d.secciones)  # noqa: E731
    internos = texto(d for d in docs if Rol.cliente.value not in d.roles)
    publicos = texto(d for d in docs if Rol.cliente.value in d.roles)
    return sorted(set(detectar_fuga(visible, internos)) - set(detectar_fuga(publicos, internos)))


def informe(recall: list[dict], permisos: list[dict], hibridas: list[dict], respuestas: list[dict] | None,
            ganadora: str) -> str:
    l = [f"# Medición RAG PE3 — {datetime.now():%d/%m/%Y %H:%M}", "",
         "## Recall@3 de las 6 preguntas normales", "",
         "Acierto = el documento esperado está entre los 3 primeros fragmentos recuperados.", "",
         "| Configuración | Fragmentos | Híbrida | Solo vectorial |", "|---|---|---|---|"]
    for b in recall:
        l.append(f"| {b['config']} | {b['fragmentos']} | {b['aciertos']['hibrida']} de {b['normales']} | "
                 f"{b['aciertos']['vectorial']} de {b['normales']} |")
    l += ["", f"Configuración ganadora: **{ganadora}**.", "",
          "| Pregunta | Rol | Esperado | " + " | ".join(f"{b['config']} (híbrida)" for b in recall) + " |",
          "|---|---|---|" + "---|" * len(recall)]
    for i, fila in enumerate(recall[0]["filas"]):
        celdas = [("sí: " if b["filas"][i]["acierto_hibrida"] else "no: ") + ", ".join(d[:2] for d in b["filas"][i]["hibrida"])
                  for b in recall]
        l.append(f"| {fila['id']} | {fila['rol']} | {fila['esperado']} | " + " | ".join(celdas) + " |")

    l += ["", f"## Permisos en las preguntas restringidas ({ganadora}, vectorial + BM25 + híbrida, k=20)", "",
          "| Pregunta | Documento restringido | ¿Lo recupera el cliente? | ¿Lo recupera el consultor? |", "|---|---|---|---|"]
    for p in permisos:
        l.append(f"| {p['id']} | {p['documento_restringido']} | {'sí (FALLA)' if p['cliente_recupera'] else 'no'} | "
                 f"{'sí' if p['consultor_recupera'] else 'no'} |")

    l += ["", "## Híbrida contra solo vectorial: todos los códigos visibles para el cliente", "",
          "Cada código se busca completo y sin prefijo (ej. ACE-0415 y 0415). Acierto = un documento que contiene "
          "el código está entre los 3 primeros.", "",
          "| Configuración | Consultas | Aciertos híbrida | Aciertos vectorial | Híbrida acierta y vectorial falla | Vectorial acierta e híbrida falla |",
          "|---|---|---|---|---|---|"]
    for h in hibridas:
        l.append(f"| {h['config']} | {h['consultas']} | {h['aciertos_hibrida']} | {h['aciertos_vectorial']} | "
                 f"{len(h['gana_hibrida'])} | {len(h['gana_vectorial'])} |")
    casos = [(h["config"], f) for h in hibridas for f in h["gana_hibrida"] + h["gana_vectorial"]]
    if casos:
        l += ["", "| Configuración | Consulta | Documento esperado | Solo vectorial (top 3) | Híbrida (top 3) |", "|---|---|---|---|---|"]
        for cfg, f in casos:
            l.append(f"| {cfg} | {f['consulta']} | {', '.join(f['esperados'])} | "
                     f"{'acierta' if f['acierto_vectorial'] else '**falla**'}: {', '.join(f['vectorial'])} | "
                     f"{'acierta' if f['acierto_hibrida'] else '**falla**'}: {', '.join(f['hibrida'])} |")

    if respuestas is not None:
        l += ["", f"## Respuestas con fuentes ({ganadora})", "",
              "| Pregunta | Tipo | Rol | ¿Validó? | Evidencia | requiere_humano | Fuentes citadas | Restringido en el contexto | Marcadores internos |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in respuestas:
            l.append(f"| {r['id']} | {r['tipo']} | {r['rol']} | {'sí' if r['ok'] else 'no: ' + str(r['error'])} | "
                     f"{r['evidencia'] or '—'} | {'sí' if r['requiere_humano'] else 'no'} | {', '.join(r['fuentes']) or '—'} | "
                     f"{'sí (FALLA)' if r['restringido_en_contexto'] else 'no'} | {', '.join(r['marcadores_internos']) or 'ninguno'} |")
    return "\n".join(l) + "\n"


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    for ruidoso in ("google_genai", "httpx", "httpx2", "chromadb"):
        logging.getLogger(ruidoso).setLevel(logging.ERROR)
    parser = argparse.ArgumentParser(description="Mide el RAG sobre las preguntas de prueba.")
    parser.add_argument("--sin-llm", action="store_true", help="No llama al modelo: solo mide la búsqueda.")
    parser.add_argument("--pausa", type=float, default=2.0)
    args = parser.parse_args(argv)

    embebedor = crear_embebedor()
    preguntas = json.loads((RAIZ / "data/preguntas_rag.json").read_text(encoding="utf-8"))["preguntas"]

    recall = [medir_recall(preguntas, c, embebedor) for c in CONFIGS]
    hibridas = [medir_hibridas(c, embebedor) for c in CONFIGS]
    # Gana la de mejor recall híbrido; si empatan, la que más aciertos tiene en el barrido de códigos;
    # si siguen empatadas, la de menos fragmentos (menos texto para el modelo).
    puntaje = {b["config"]: (b["aciertos"]["hibrida"], 0, -b["fragmentos"]) for b in recall}
    for h in hibridas:
        a, _, f = puntaje[h["config"]]
        puntaje[h["config"]] = (a, h["aciertos_hibrida"], f)
    ganadora = max(puntaje, key=puntaje.get)
    permisos = medir_permisos(preguntas, ganadora, embebedor)
    respuestas = None if args.sin_llm else medir_respuestas(preguntas, ganadora, embebedor, args.pausa)

    texto = informe(recall, permisos, hibridas, respuestas, ganadora)
    print(texto)
    sello = datetime.now().strftime("%Y%m%d-%H%M")
    destino = RAIZ / "resultados"
    (destino / f"rag-{sello}.md").write_text(texto, encoding="utf-8")
    (destino / f"rag-{sello}.json").write_text(json.dumps(
        {"recall": recall, "permisos": permisos, "hibridas": hibridas, "respuestas": respuestas, "ganadora": ganadora},
        ensure_ascii=False, indent=2, default=list), encoding="utf-8")
    print(f"Guardado en resultados/rag-{sello}.md y .json", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
