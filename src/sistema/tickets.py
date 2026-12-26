"""Sistema del cliente simulado: la mesa de tickets de soporte de Distribuidora Las Acequias.

Es una base SQLite que hace de "sistema legacy". En la PE5 se reemplaza por la integración real
sin cambiar el contrato del servidor MCP, que solo llama a estas funciones.

Uso:
    python -m src.sistema.tickets --reiniciar   # vuelve a los datos iniciales
"""

import argparse
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
RUTA_POR_DEFECTO = RAIZ / "data" / "sistema_laq.sqlite"

CLASIFICACIONES = ("retrabajo", "cambio_alcance")
ESTADOS = ("abierto", "en_curso", "cerrado")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    numero INTEGER PRIMARY KEY,
    cliente TEXT NOT NULL,
    titulo TEXT NOT NULL,
    descripcion TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('abierto', 'en_curso', 'cerrado')),
    clasificacion TEXT NOT NULL DEFAULT 'sin_clasificar'
        CHECK (clasificacion IN ('sin_clasificar', 'retrabajo', 'cambio_alcance')),
    documento_respaldo TEXT,
    cita_respaldo TEXT,
    horas_cargadas REAL NOT NULL DEFAULT 0,
    creado TEXT NOT NULL,
    actualizado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS historial_clasificacion (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    numero INTEGER NOT NULL REFERENCES tickets(numero),
    anterior TEXT NOT NULL,
    nueva TEXT NOT NULL,
    documento_respaldo TEXT NOT NULL,
    cita_respaldo TEXT NOT NULL,
    aprobado_por TEXT NOT NULL,
    fecha TEXT NOT NULL
);
"""

TICKETS_INICIALES = [
    (4512, "Remitos sin leyenda de transporte",
     "Los remitos del depósito de Luján de Cuyo salían sin la leyenda de transporte.",
     "cerrado", "retrabajo", "07-ticket-4512", "Retrabajo: la leyenda estaba entregada y aceptada para el depósito principal", 1.5, "2026-06-03"),
    (4537, "Percepciones de Ingresos Brutos mal calculadas",
     "Facturas a clientes de San Rafael con alícuota de percepción distinta de la del padrón.",
     "cerrado", "sin_clasificar", None, None, 2.0, "2026-07-21"),
    (4555, "Saldo anterior después de la actualización de agosto",
     "Las facturas de cuenta corriente dejaron de mostrar el saldo anterior al pie.",
     "cerrado", "retrabajo", "13-historial-tickets", "La configuración CFG-214 se había aceptado en mayo.", 6.0, "2026-08-18"),
    (4601, "Reporte de cobranzas sin las retenciones de un vendedor",
     "El vendedor de la zona Este dice que el reporte de cobranzas por vendedor no le muestra las retenciones "
     "desde el cierre de noviembre. Antes las veía.", "abierto", "sin_clasificar", None, None, 0.0, "2026-12-02"),
    (4602, "Pedido de app para que los repartidores registren entregas",
     "La empresa pide una aplicación para que los repartidores registren las entregas desde el celular "
     "con foto del remito firmado.", "abierto", "sin_clasificar", None, None, 0.0, "2026-12-04"),
    (4603, "Intereses por mora en el reporte de antigüedad de saldos",
     "La administración quiere que el reporte de antigüedad de saldos (REP-CC-02) calcule intereses por mora.",
     "abierto", "sin_clasificar", None, None, 0.0, "2026-12-09"),
    (4604, "Pedido bloqueado de un cliente mayorista",
     "Un cliente mayorista no puede cargar pedidos desde el lunes.", "en_curso", "sin_clasificar", None, None, 0.5,
     "2026-12-14"),
]


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ruta_base(ruta: Path | None = None) -> Path:
    """La base se puede cambiar con SISTEMA_LAQ_DB (las pruebas usan una temporal)."""
    return Path(ruta or os.environ.get("SISTEMA_LAQ_DB") or RUTA_POR_DEFECTO)


def conectar(ruta: Path | None = None) -> sqlite3.Connection:
    ruta = ruta_base(ruta)
    nueva = not ruta.exists()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    if nueva:
        _cargar_iniciales(con)
    return con


def _cargar_iniciales(con: sqlite3.Connection) -> None:
    for (numero, titulo, desc, estado, clasif, doc, cita, horas, creado) in TICKETS_INICIALES:
        con.execute(
            "INSERT INTO tickets (numero, cliente, titulo, descripcion, estado, clasificacion, documento_respaldo, "
            "cita_respaldo, horas_cargadas, creado, actualizado) VALUES (?, 'LAQ', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (numero, titulo, desc, estado, clasif, doc, cita, horas, creado, creado),
        )
    con.commit()


def reiniciar(ruta: Path | None = None) -> None:
    ruta = ruta_base(ruta)
    if ruta.exists():
        ruta.unlink()
    conectar(ruta).close()


def _a_dict(fila: sqlite3.Row) -> dict:
    return {k: fila[k] for k in fila.keys()}


def consultar_ticket(numero: int, ruta: Path | None = None) -> dict | None:
    with conectar(ruta) as con:
        fila = con.execute("SELECT * FROM tickets WHERE numero = ?", (numero,)).fetchone()
        if fila is None:
            return None
        ticket = _a_dict(fila)
        ticket["historial"] = [_a_dict(h) for h in con.execute(
            "SELECT anterior, nueva, documento_respaldo, aprobado_por, fecha FROM historial_clasificacion "
            "WHERE numero = ? ORDER BY id", (numero,))]
        return ticket


def listar_tickets(estado: str = "abierto", ruta: Path | None = None) -> list[dict]:
    with conectar(ruta) as con:
        if estado == "todos":
            filas = con.execute("SELECT numero, titulo, estado, clasificacion FROM tickets ORDER BY numero")
        else:
            filas = con.execute("SELECT numero, titulo, estado, clasificacion FROM tickets WHERE estado = ? "
                                "ORDER BY numero", (estado,))
        return [_a_dict(f) for f in filas]


class OperacionInvalida(ValueError):
    pass


def registrar_clasificacion(numero: int, clasificacion: str, documento_respaldo: str, cita_respaldo: str,
                            aprobado_por: str, ruta: Path | None = None) -> dict:
    """Escribe la clasificación del ticket y deja el cambio en el historial (quién y cuándo)."""
    if clasificacion not in CLASIFICACIONES:
        raise OperacionInvalida(f"Clasificación inválida: {clasificacion!r}. Opciones: {', '.join(CLASIFICACIONES)}.")
    if not cita_respaldo.strip() or not documento_respaldo.strip():
        raise OperacionInvalida("La clasificación necesita el documento y la cita que la respaldan.")
    if not aprobado_por.strip():
        raise OperacionInvalida("Falta quién aprobó la clasificación.")
    with conectar(ruta) as con:
        fila = con.execute("SELECT clasificacion, estado FROM tickets WHERE numero = ?", (numero,)).fetchone()
        if fila is None:
            raise OperacionInvalida(f"No existe el ticket {numero}.")
        if fila["estado"] == "cerrado":
            raise OperacionInvalida(f"El ticket {numero} está cerrado; no se reclasifica.")
        ahora = _ahora()
        con.execute("UPDATE tickets SET clasificacion = ?, documento_respaldo = ?, cita_respaldo = ?, actualizado = ? "
                    "WHERE numero = ?", (clasificacion, documento_respaldo, cita_respaldo, ahora, numero))
        con.execute("INSERT INTO historial_clasificacion (numero, anterior, nueva, documento_respaldo, cita_respaldo, "
                    "aprobado_por, fecha) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (numero, fila["clasificacion"], clasificacion, documento_respaldo, cita_respaldo, aprobado_por, ahora))
        con.commit()
    return consultar_ticket(numero, ruta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sistema de tickets simulado de LAQ.")
    parser.add_argument("--reiniciar", action="store_true", help="Borra la base y carga los tickets iniciales.")
    args = parser.parse_args()
    if args.reiniciar:
        reiniciar()
    for t in listar_tickets("todos"):
        print(f"{t['numero']}  {t['estado']:<9} {t['clasificacion']:<15} {t['titulo']}")
