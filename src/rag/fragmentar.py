"""Dos formas de dividir los documentos en fragmentos, para compararlas en la medición."""

from dataclasses import dataclass

from src.contratos import Rol
from src.rag.documentos import Documento


@dataclass(frozen=True)
class ConfigFragmentado:
    nombre: str
    modo: str  # "seccion": respeta las secciones; "fijo": ventana corrida sobre todo el texto
    tamano: int  # caracteres
    solape: int


CONFIGS = {
    "seccion_600": ConfigFragmentado("seccion_600", "seccion", 600, 100),
    "fijo_250": ConfigFragmentado("fijo_250", "fijo", 250, 50),
}
CONFIG_POR_DEFECTO = "seccion_600"


@dataclass
class Fragmento:
    id: str  # único dentro de la colección del cliente
    texto: str
    metadatos: dict


def ventanas(texto: str, tamano: int, solape: int) -> list[tuple[int, str]]:
    """Corta en ventanas de hasta `tamano` caracteres sin partir palabras. Devuelve (inicio, texto)."""
    if len(texto) <= tamano:
        return [(0, texto)]
    piezas, inicio = [], 0
    while inicio < len(texto):
        fin = min(inicio + tamano, len(texto))
        if fin < len(texto):
            corte = texto.rfind(" ", inicio + tamano // 2, fin)
            fin = corte if corte > inicio else fin
        piezas.append((inicio, texto[inicio:fin].strip()))
        if fin >= len(texto):
            break
        siguiente = fin - solape
        espacio = texto.find(" ", siguiente, fin)
        inicio = espacio + 1 if espacio != -1 else siguiente
    return [p for p in piezas if p[1]]


def _metadatos(doc: Documento, cliente: str, seccion: str, fragmento_id: str) -> dict:
    meta = {
        "cliente": cliente,
        "documento": doc.id,
        "titulo": doc.titulo,
        "tipo": doc.tipo,
        "fecha": doc.fecha,
        "seccion": seccion,
        "fragmento_id": fragmento_id,
        "roles": ",".join(doc.roles),
    }
    # Chroma filtra con valores escalares: un booleano por rol.
    for rol in Rol:
        meta[f"lee_{rol.value}"] = rol.value in doc.roles
    return meta


def fragmentar(doc: Documento, config: ConfigFragmentado, cliente: str) -> list[Fragmento]:
    trozos: list[tuple[str, str]] = []  # (sección, texto)
    if config.modo == "seccion":
        for sec in doc.secciones:
            for _, pieza in ventanas(sec.texto, config.tamano, config.solape):
                trozos.append((sec.titulo, pieza))
    elif config.modo == "fijo":
        completo, limites = "", []
        for sec in doc.secciones:
            limites.append((len(completo), sec.titulo))
            completo += f"{sec.titulo}. {sec.texto}\n"
        for inicio, pieza in ventanas(completo.strip(), config.tamano, config.solape):
            seccion = [t for pos, t in limites if pos <= inicio][-1]
            trozos.append((seccion, pieza))
    else:
        raise ValueError(f"Modo de fragmentado desconocido: {config.modo}")

    fragmentos = []
    for n, (seccion, pieza) in enumerate(trozos, start=1):
        fragmento_id = f"{doc.id}#{n:02d}"
        # El título del documento y la sección viajan en el texto: ayudan a la búsqueda y a la cita.
        texto = f"{doc.titulo} · {seccion}\n{pieza}"
        fragmentos.append(Fragmento(f"{cliente}:{fragmento_id}", texto, _metadatos(doc, cliente, seccion, fragmento_id)))
    return fragmentos
