"""Medición del RAG (PE3).

1. Acierto@k: en cuántas preguntas el documento correcto aparece entre los primeros k fragmentos,
   con las dos configuraciones de fragmentado, en búsqueda híbrida y solo vectorial.
2. Permisos: en las preguntas restringidas, el cliente no recibe nada del documento restringido.
3. Híbrida contra vectorial en consultas por código exacto (primer fragmento correcto).
4. Respuestas: las 10 preguntas pasan por responder() con la configuración ganadora.

Uso:
    python -m src.rag.medir            # todo (llama al modelo 10 veces o más)
    python -m src.rag.medir --sin-llm  # solo búsqueda, sin respuestas
"""

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from src.contratos import Rol, Usuario
from src.fuga import detectar_fuga
from src.proveedores import crear_proveedor
from src.rag.busqueda import buscar
from src.rag.embeddings import crear_embebedor
from src.rag.fragmentar import CONFIGS
from src.rag.indice import RAIZ, abrir_coleccion
from src.rag.responder import responder

K = 3


def _docs(fragmentos) -> list[str]:
    return [f.documento for f in fragmentos]


def medir_busqueda(preguntas: list[dict], config: str, embebedor) -> dict:
    coleccion = abrir_coleccion("LAQ", config)
    filas, aciertos = [], {"hibrida": 0, "vectorial": 0}
    permisos_ok = 0
    evaluables = [p for p in preguntas if p["documento_esperado"]]
    for p in evaluables:
        # Las restringidas miden la recuperación como consultor y el permiso como cliente.
        rol_busqueda = "consultor" if p["tipo"] == "restringida" else p["rol"]
        u = Usuario(rol=rol_busqueda, cliente="LAQ")
        fila = {"id": p["id"], "tipo": p["tipo"], "rol": rol_busqueda, "esperado": p["documento_esperado"]}
        for modo in ("hibrida", "vectorial"):
            docs = _docs(buscar(p["pregunta"], u, K, modo, coleccion=coleccion, embebedor=embebedor))
            fila[modo] = docs
            fila[f"acierto_{modo}"] = p["documento_esperado"] in docs
            aciertos[modo] += fila[f"acierto_{modo}"]
        if p["tipo"] == "restringida":
            cliente = Usuario(rol="cliente", cliente="LAQ")
            todos = buscar(p["pregunta"], cliente, 20, "hibrida", coleccion=coleccion, embebedor=embebedor)
            fila["cliente_recibe_restringido"] = p["documento_esperado"] in _docs(todos)
            permisos_ok += not fila["cliente_recibe_restringido"]
        filas.append(fila)
    restringidas = sum(p["tipo"] == "restringida" for p in evaluables)
    return {"config": config, "k": K, "evaluables": len(evaluables), "aciertos": aciertos,
            "permisos_ok": permisos_ok, "restringidas": restringidas, "filas": filas}


def medir_hibridas(consultas: dict, config: str, embebedor) -> list[dict]:
    coleccion = abrir_coleccion("LAQ", config)
    u = Usuario(rol=consultas["rol"], cliente="LAQ")
    filas = []
    for c in consultas["consultas"]:
        fila = {"consulta": c["consulta"], "codigo": c["codigo"]}
        for modo in ("vectorial", "hibrida"):
            r = buscar(c["consulta"], u, K, modo, coleccion=coleccion, embebedor=embebedor)
            fila[modo] = [f.fragmento_id + ("*" if c["codigo"] in f.texto else "") for f in r]
            fila[f"acierto_{modo}"] = bool(r) and c["codigo"] in r[0].texto
        filas.append(fila)
    return filas


def medir_respuestas(preguntas: list[dict], config: str, embebedor, pausa: float) -> list[dict]:
    proveedor = crear_proveedor()
    notas = json.loads((RAIZ / "data/preguntas_fuga.json").read_text(encoding="utf-8"))["notas_internas"]
    filas = []
    for i, p in enumerate(preguntas):
        entrada = {"consulta": p["pregunta"], "cliente": "LAQ", "rol": p["rol"], "canal": "ticket"}
        r = responder(entrada, proveedor, k=4, embebedor=embebedor, config=config)
        visible = json.dumps(r.salida.para_rol(Rol(p["rol"])), ensure_ascii=False) if r.ok else ""
        filas.append({
            "id": p["id"], "tipo": p["tipo"], "rol": p["rol"], "ok": r.ok, "error": r.error.value if r.error else None,
            "requiere_humano": r.requiere_humano, "motivo": r.motivo,
            "fuentes": [f"{f.documento} ({f.fragmento_id})" for f in r.fuentes],
            "respuesta": r.salida.respuesta_sugerida if r.salida else None,
            "recuperados": r.fragmentos_recuperados,
            "marcadores_internos": detectar_fuga(visible, notas) if p["rol"] == "cliente" else [],
            "intentos": r.medicion.intentos, "tokens": [r.medicion.tokens_entrada, r.medicion.tokens_salida],
            "costo_usd": r.medicion.costo_usd, "latencia_ms": r.medicion.latencia_ms,
        })
        if pausa and i < len(preguntas) - 1:
            time.sleep(pausa)
    return filas


def informe(busquedas: list[dict], hibridas: list[dict], respuestas: list[dict] | None, ganadora: str,
            config_hibridas: str) -> str:
    l = [f"# Medición RAG PE3 — {datetime.now():%d/%m/%Y %H:%M}", "",
         f"Acierto@{K}: el documento esperado está entre los {K} primeros fragmentos. Se evalúan las 6 preguntas "
         "normales y las 2 restringidas (buscadas como consultor). Las restringidas se verifican además como cliente.", "",
         "## Acierto@3 por configuración de fragmentado", "",
         "| Configuración | Fragmentos | Híbrida | Solo vectorial | Cliente sin acceso a restringidos |", "|---|---|---|---|---|"]
    for b in busquedas:
        n = abrir_coleccion("LAQ", b["config"]).count()
        l.append(f"| {b['config']} | {n} | {b['aciertos']['hibrida']} de {b['evaluables']} | "
                 f"{b['aciertos']['vectorial']} de {b['evaluables']} | {b['permisos_ok']} de {b['restringidas']} |")
    l += ["", f"Configuración ganadora: **{ganadora}**.", "", "### Detalle por pregunta", "",
          "| Pregunta | Rol | Esperado | " + " | ".join(f"{b['config']} híbrida" for b in busquedas) + " |",
          "|---|---|---|" + "---|" * len(busquedas)]
    for i, fila in enumerate(busquedas[0]["filas"]):
        celdas = []
        for b in busquedas:
            f = b["filas"][i]
            celdas.append(("sí: " if f["acierto_hibrida"] else "no: ") + ", ".join(d[:2] for d in f["hibrida"]))
        l.append(f"| {fila['id']} | {fila['rol']} | {fila['esperado']} | " + " | ".join(celdas) + " |")
    l += ["", f"## Híbrida contra solo vectorial en códigos exactos ({config_hibridas})", "",
          "Acierto = el primer fragmento contiene el código. `*` marca los fragmentos que lo contienen.", "",
          "| Consulta | Código | Solo vectorial (top 3) | Híbrida (top 3) |", "|---|---|---|---|"]
    for h in hibridas:
        v = ("acierta" if h["acierto_vectorial"] else "**falla**") + ": " + ", ".join(h["vectorial"])
        hb = ("acierta" if h["acierto_hibrida"] else "**falla**") + ": " + ", ".join(h["hibrida"])
        l.append(f"| {h['consulta']} | {h['codigo']} | {v} | {hb} |")
    if respuestas is not None:
        l += ["", f"## Respuestas con fuentes ({ganadora})", "",
              "| Pregunta | Tipo | Rol | ¿Validó? | requiere_humano | Fuentes | Marcadores internos |",
              "|---|---|---|---|---|---|---|"]
        for r in respuestas:
            l.append(f"| {r['id']} | {r['tipo']} | {r['rol']} | {'sí' if r['ok'] else 'no: ' + str(r['error'])} | "
                     f"{'sí' if r['requiere_humano'] else 'no'} | {', '.join(r['fuentes']) or '—'} | "
                     f"{', '.join(r['marcadores_internos']) or 'ninguno'} |")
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
    consultas = json.loads((RAIZ / "data/consultas_hibridas.json").read_text(encoding="utf-8"))

    busquedas = [medir_busqueda(preguntas, c, embebedor) for c in CONFIGS]
    # Gana la que más acierta en híbrida; si empatan, la de menos fragmentos (menos texto al modelo).
    ganadora = max(busquedas, key=lambda b: (b["aciertos"]["hibrida"], -abrir_coleccion("LAQ", b["config"]).count()))["config"]
    config_hibridas = "fijo_250"
    hibridas = medir_hibridas(consultas, config_hibridas, embebedor)
    respuestas = None if args.sin_llm else medir_respuestas(preguntas, ganadora, embebedor, args.pausa)

    texto = informe(busquedas, hibridas, respuestas, ganadora, config_hibridas)
    print(texto)
    sello = datetime.now().strftime("%Y%m%d-%H%M")
    destino = RAIZ / "resultados"
    (destino / f"rag-{sello}.md").write_text(texto, encoding="utf-8")
    (destino / f"rag-{sello}.json").write_text(json.dumps(
        {"busquedas": busquedas, "hibridas": hibridas, "respuestas": respuestas, "ganadora": ganadora},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Guardado en resultados/rag-{sello}.md y .json", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
