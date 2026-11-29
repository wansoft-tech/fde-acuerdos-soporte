"""Lectura y limpieza de los documentos del cliente.

Cada documento es un markdown con un encabezado de metadatos:

    ---
    titulo: Documento de alcance
    tipo: alcance
    fecha: 2026-02-27
    roles: consultor, cliente
    ---

Un documento sin `roles` no se ingiere: nunca se asume que algo es público.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from src.contratos import Rol

ROLES_VALIDOS = {r.value for r in Rol}


class DocumentoInvalido(ValueError):
    pass


@dataclass
class Seccion:
    titulo: str
    texto: str


@dataclass
class Documento:
    id: str
    titulo: str
    tipo: str
    fecha: str
    roles: tuple[str, ...]
    secciones: list[Seccion] = field(default_factory=list)


def limpiar(texto: str) -> str:
    """Saca espacios repetidos y líneas vacías de más; conserva los saltos de línea de las listas."""
    lineas = [re.sub(r"[ \t]+", " ", l).strip() for l in texto.splitlines()]
    limpio = "\n".join(lineas)
    return re.sub(r"\n{3,}", "\n\n", limpio).strip()


def _encabezado(crudo: str, ruta: Path) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", crudo, re.S)
    if not m:
        raise DocumentoInvalido(f"{ruta.name}: falta el encabezado de metadatos entre '---'.")
    meta = {}
    for linea in m.group(1).splitlines():
        if ":" in linea:
            clave, valor = linea.split(":", 1)
            meta[clave.strip()] = valor.strip()
    return meta, m.group(2)


def leer_documento(ruta: Path) -> Documento:
    meta, cuerpo = _encabezado(ruta.read_text(encoding="utf-8"), ruta)
    roles = tuple(r.strip() for r in meta.get("roles", "").split(",") if r.strip())
    if not roles:
        raise DocumentoInvalido(f"{ruta.name}: no declara roles; no se ingiere.")
    desconocidos = set(roles) - ROLES_VALIDOS
    if desconocidos:
        raise DocumentoInvalido(f"{ruta.name}: roles desconocidos {sorted(desconocidos)}.")

    secciones: list[Seccion] = []
    actual, lineas = "Introducción", []
    for linea in cuerpo.splitlines():
        if linea.startswith("# "):  # título del documento: ya está en los metadatos
            continue
        if linea.startswith("## "):
            if limpiar("\n".join(lineas)):
                secciones.append(Seccion(actual, limpiar("\n".join(lineas))))
            actual, lineas = linea[3:].strip(), []
        else:
            lineas.append(linea)
    if limpiar("\n".join(lineas)):
        secciones.append(Seccion(actual, limpiar("\n".join(lineas))))

    return Documento(
        id=ruta.stem,
        titulo=meta.get("titulo", ruta.stem),
        tipo=meta.get("tipo", ""),
        fecha=meta.get("fecha", ""),
        roles=roles,
        secciones=secciones,
    )


def leer_carpeta(carpeta: Path) -> list[Documento]:
    rutas = sorted(Path(carpeta).glob("*.md"))
    if not rutas:
        raise DocumentoInvalido(f"No hay documentos .md en {carpeta}.")
    return [leer_documento(r) for r in rutas]
