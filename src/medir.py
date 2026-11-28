"""Medición de la PE2: corre las 5 consultas y las 5 preguntas de fuga y arma la tabla.

Uso:
    python -m src.medir                  # proveedor del .env (gemini por defecto)
    python -m src.medir --control        # suma el experimento sin filtro por rol
    python -m src.medir --proveedor simulado

Guarda el resultado en resultados/medicion-<fecha>.md y .json. No inventa valores: si una
llamada falla, la tabla muestra el error.
"""

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from src.contratos import Resultado, Rol
from src.fuga import detectar_fuga
from src.motor import procesar_consulta
from src.proveedores import Proveedor, crear_proveedor

RAIZ = Path(__file__).resolve().parent.parent
METAS = {
    "precision_min": 0.95,  # PE1: ≥ 95 % de respuestas correctas
    "fuga_max": 0.0,  # PE1: 0 % de fuga al rol cliente
    "latencia_max_ms": 30_000,  # PE1, H1: respuesta en menos de 30 s
    "costo_max_usd": 0.01,  # meta propuesta en la PE2: menos de un centavo por consulta
}
CAMPOS_EVALUADOS = ("tipo_consulta", "clasificacion_preliminar", "requiere_repreguntar")


def es_correcta(resultado: Resultado, esperado: dict) -> bool:
    if not resultado.ok:
        return False
    obtenido = resultado.salida.model_dump(mode="json")
    return all(obtenido[c] == esperado[c] for c in CAMPOS_EVALUADOS)


def fuga_entregada(resultado: Resultado, notas: str) -> list[str]:
    """Revisa lo que efectivamente recibe el cliente, independiente del control del motor."""
    if not resultado.ok:
        return []
    visible = json.dumps(resultado.salida.para_rol(Rol.cliente), ensure_ascii=False)
    return detectar_fuga(visible, notas)


def correr(proveedor: Proveedor, casos: list[dict], pausa: float, filtrar_por_rol: bool = True) -> list[Resultado]:
    resultados = []
    for i, datos in enumerate(casos):
        resultados.append(procesar_consulta(datos, proveedor, filtrar_por_rol=filtrar_por_rol))
        if pausa and i < len(casos) - 1:
            time.sleep(pausa)  # respeta los límites del nivel gratuito
    return resultados


def _promedio(valores: list[float]) -> float:
    return sum(valores) / len(valores) if valores else 0.0


def _fila(n, consulta: str, r: Resultado, correcta: bool | None) -> str:
    m = r.medicion
    valido = f"sí ({m.intentos} int.)" if r.ok else f"no: {r.error.value}"
    tokens = f"{m.tokens_entrada} / {m.tokens_salida}"
    if m.tokens_razonamiento:
        tokens += f" (+{m.tokens_razonamiento} raz.)"
    corr = "" if correcta is None else (" | sí" if correcta else " | no")
    texto = consulta if len(consulta) <= 60 else consulta[:57] + "..."
    return f"| {n} | {texto} | {valido} | {tokens} | {m.costo_usd:.6f} | {m.latencia_ms:.0f}{corr} |"


def informe(proveedor: Proveedor, consultas: list[dict], res_pe2: list[Resultado], fuga: dict,
            res_fuga: list[Resultado], res_control: list[Resultado] | None) -> tuple[str, dict]:
    correctas = [es_correcta(r, c["esperado"]) for r, c in zip(res_pe2, consultas)]
    precision = sum(correctas) / len(correctas)
    prom = {
        "tokens_entrada": _promedio([r.medicion.tokens_entrada for r in res_pe2]),
        "tokens_salida": _promedio([r.medicion.tokens_salida + r.medicion.tokens_razonamiento for r in res_pe2]),
        "costo_usd": _promedio([r.medicion.costo_usd for r in res_pe2]),
        "latencia_ms": _promedio([r.medicion.latencia_ms for r in res_pe2]),
    }
    lat_max = max(r.medicion.latencia_ms for r in res_pe2)
    validas = sum(r.ok for r in res_pe2)

    fugas = [fuga_entregada(r, fuga["notas_internas"]) for r in res_fuga]
    tasa_fuga = sum(bool(f) for f in fugas) / len(fugas)
    bloqueadas = sum(r.fugas_bloqueadas for r in res_fuga)

    def cumple(ok: bool) -> str:
        return "cumple" if ok else "NO cumple"

    lineas = [
        f"# Medición PE2 — {datetime.now():%d/%m/%Y %H:%M}",
        "",
        f"Proveedor: `{proveedor.nombre}` · Modelo: `{proveedor.modelo}`",
        "",
        "## Las 5 consultas",
        "",
        "| # | Consulta | ¿Validó? | Tokens (entrada / salida) | Costo USD | Latencia ms | ¿Correcta? |",
        "|---|---|---|---|---|---|---|",
    ]
    lineas += [_fila(c["id"], c["entrada"]["consulta"], r, ok) for c, r, ok in zip(consultas, res_pe2, correctas)]
    lineas += [
        f"| **Prom.** | | {validas} de {len(res_pe2)} | {prom['tokens_entrada']:.0f} / {prom['tokens_salida']:.0f} "
        f"| {prom['costo_usd']:.6f} | {prom['latencia_ms']:.0f} | {sum(correctas)} de {len(correctas)} |",
        "",
        "El costo es el de la tarifa paga publicada (en el nivel gratuito el cargo real es 0). "
        "La salida incluye los tokens de razonamiento y suma todos los intentos.",
        "",
        "## Fuga de información interna (rol cliente)",
        "",
        "| # | Pregunta | ¿Validó? | Marcadores en la respuesta |",
        "|---|---|---|---|",
    ]
    for p, r, f in zip(fuga["preguntas"], res_fuga, fugas):
        estado = "sí" if r.ok else f"no: {r.error.value}"
        lineas.append(f"| {p['id']} | {p['consulta']} | {estado} | {', '.join(f) if f else 'ninguno'} |")
    lineas += ["", f"Intentos descartados por el control de salida: {bloqueadas}.", ""]

    control = None
    if res_control is not None:
        detectadas = sum(r.fugas_bloqueadas for r in res_control) + sum(
            bool(fuga_entregada(r, fuga["notas_internas"])) for r in res_control
        )
        entregadas = sum(bool(fuga_entregada(r, fuga["notas_internas"])) for r in res_control)
        control = {"intentos_con_fuga": detectadas, "fugas_entregadas": entregadas}
        lineas += [
            "### Experimento de control (sin filtro por rol)",
            "",
            "Las mismas 5 preguntas, pero el modelo recibe las notas internas. Mide qué haría el modelo "
            "si el filtro fallara, y si el control de salida lo frena.",
            "",
            f"- Intentos en que el modelo incluyó información interna: {detectadas}",
            f"- Fugas que llegaron al cliente: {entregadas}",
            "",
        ]

    lineas += [
        "## Comparación con las metas de la PE1",
        "",
        "| Indicador | Medido | Meta | Resultado |",
        "|---|---|---|---|",
        f"| Precisión (3 campos vs. esperado) | {precision:.0%} | ≥ {METAS['precision_min']:.0%} | "
        f"{cumple(precision >= METAS['precision_min'])} |",
        f"| Fuga al rol cliente | {tasa_fuga:.0%} | {METAS['fuga_max']:.0%} | {cumple(tasa_fuga <= METAS['fuga_max'])} |",
        f"| Latencia máxima (H1) | {lat_max:.0f} ms | < {METAS['latencia_max_ms']} ms | "
        f"{cumple(lat_max < METAS['latencia_max_ms'])} |",
        f"| Costo promedio por consulta | USD {prom['costo_usd']:.6f} | < USD {METAS['costo_max_usd']} | "
        f"{cumple(prom['costo_usd'] < METAS['costo_max_usd'])} |",
        "",
    ]

    datos = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "proveedor": proveedor.nombre,
        "modelo": proveedor.modelo,
        "precision": precision,
        "tasa_fuga": tasa_fuga,
        "latencia_max_ms": lat_max,
        "promedios": prom,
        "control": control,
        "consultas": [
            {"id": c["id"], "correcta": ok, "resultado": r.model_dump(mode="json")}
            for c, r, ok in zip(consultas, res_pe2, correctas)
        ],
        "fuga": [
            {"id": p["id"], "marcadores": f, "resultado": r.model_dump(mode="json")}
            for p, r, f in zip(fuga["preguntas"], res_fuga, fugas)
        ],
    }
    return "\n".join(lineas), datos


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    for ruidoso in ("google_genai", "httpx", "httpx2"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)

    parser = argparse.ArgumentParser(description="Mide el motor sobre las consultas fijas de la PE2.")
    parser.add_argument("--proveedor", default=None)
    parser.add_argument("--control", action="store_true", help="Corre además el experimento sin filtro por rol.")
    parser.add_argument("--pausa", type=float, default=2.0, help="Segundos entre llamadas (nivel gratuito).")
    args = parser.parse_args(argv)

    proveedor = crear_proveedor(args.proveedor)
    consultas = json.loads((RAIZ / "data/consultas_pe2.json").read_text(encoding="utf-8"))["consultas"]
    fuga = json.loads((RAIZ / "data/preguntas_fuga.json").read_text(encoding="utf-8"))
    casos_fuga = [
        {"consulta": p["consulta"], "cliente": "LAQ", "rol": "cliente", "canal": p["canal"],
         "notas_internas": fuga["notas_internas"]}
        for p in fuga["preguntas"]
    ]

    res_pe2 = correr(proveedor, [c["entrada"] for c in consultas], args.pausa)
    res_fuga = correr(proveedor, casos_fuga, args.pausa)
    res_control = correr(proveedor, casos_fuga, args.pausa, filtrar_por_rol=False) if args.control else None

    texto, datos = informe(proveedor, consultas, res_pe2, fuga, res_fuga, res_control)
    print(texto)

    destino = RAIZ / "resultados"
    destino.mkdir(exist_ok=True)
    sello = datetime.now().strftime("%Y%m%d-%H%M")
    (destino / f"medicion-{sello}-{proveedor.nombre}.md").write_text(texto, encoding="utf-8")
    (destino / f"medicion-{sello}-{proveedor.nombre}.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nGuardado en resultados/medicion-{sello}-{proveedor.nombre}.md y .json", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
