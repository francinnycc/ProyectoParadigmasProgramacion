"""Persistencia de escenarios y ejecuciones en SQLite (RF-10).

Persona 6. Cada ejecución guarda su identificador, fecha, algoritmo,
parámetros, semilla, plan resultante, métricas, diagnóstico de reglas y una
instantánea del escenario usado. Abrir una ejecución devuelve exactamente lo
guardado, sin recalcular nada. Toda escritura ocurre dentro de una transacción
para no dejar resultados parciales.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from .excepciones import ValidacionError
from .models import Asignacion, Escenario
from .scenarios import ErrorEscenario, escenario_a_dict, escenario_desde_dict, huella_escenario

RUTA_PREDETERMINADA = Path("datos") / "planificador.db"

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS escenarios (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    semilla INTEGER,
    huella TEXT NOT NULL,
    fecha TEXT NOT NULL,
    datos TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS instantaneas (
    huella TEXT PRIMARY KEY,
    datos TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ejecuciones (
    id TEXT PRIMARY KEY,
    numero INTEGER NOT NULL UNIQUE,
    fecha TEXT NOT NULL,
    algoritmo TEXT NOT NULL,
    escenario_id TEXT NOT NULL,
    escenario_huella TEXT NOT NULL REFERENCES instantaneas(huella),
    semilla INTEGER,
    estado TEXT NOT NULL,
    tiempo_segundos REAL NOT NULL,
    parametros TEXT NOT NULL,
    asignaciones TEXT NOT NULL,
    pendientes TEXT NOT NULL,
    metricas TEXT NOT NULL,
    reporte TEXT NOT NULL,
    aptitud TEXT,
    historial TEXT NOT NULL
);
"""


class ErrorPersistencia(Exception):
    """Error controlado al leer o escribir la base de datos."""


@dataclass(frozen=True, slots=True)
class Ejecucion:
    algoritmo: str
    escenario_id: str
    escenario_huella: str
    semilla: int | None
    parametros: Mapping[str, object]
    asignaciones: tuple[Asignacion, ...]
    pendientes: tuple[tuple[str, str], ...]
    metricas: Mapping[str, object]
    reporte: Mapping[str, object]
    tiempo_segundos: float
    aptitud: tuple[float, ...] | None = None
    historial: tuple[tuple[float, ...], ...] = ()
    id: str = ""
    fecha: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def estado(self) -> str:
        return "FACTIBLE" if self.metricas.get("factible") else "NO FACTIBLE"


def asignacion_a_dict(asignacion: Asignacion) -> dict[str, object]:
    return {
        "actividad_id": asignacion.actividad_id,
        "recursos_ids": list(asignacion.recursos_ids),
        "inicio": asignacion.inicio.isoformat(),
        "fin": asignacion.fin.isoformat(),
        "costo": asignacion.costo,
    }


def asignacion_desde_dict(datos: Mapping[str, object]) -> Asignacion:
    try:
        return Asignacion(
            datos["actividad_id"],
            tuple(datos["recursos_ids"]),
            datetime.fromisoformat(datos["inicio"]),
            datetime.fromisoformat(datos["fin"]),
            datos["costo"],
        )
    except (KeyError, TypeError, ValueError, ValidacionError) as error:
        raise ErrorPersistencia(f"asignación guardada inválida: {error}") from error


def ejecucion_a_dict(ejecucion: Ejecucion) -> dict[str, object]:
    return {
        "id": ejecucion.id,
        "fecha": ejecucion.fecha,
        "algoritmo": ejecucion.algoritmo,
        "escenario_id": ejecucion.escenario_id,
        "escenario_huella": ejecucion.escenario_huella,
        "semilla": ejecucion.semilla,
        "estado": ejecucion.estado,
        "tiempo_segundos": ejecucion.tiempo_segundos,
        "parametros": dict(ejecucion.parametros),
        "asignaciones": [asignacion_a_dict(a) for a in ejecucion.asignaciones],
        "pendientes": [list(p) for p in ejecucion.pendientes],
        "metricas": dict(ejecucion.metricas),
        "reporte": dict(ejecucion.reporte),
        "aptitud": list(ejecucion.aptitud) if ejecucion.aptitud is not None else None,
        "historial": [list(h) for h in ejecucion.historial],
    }


def _json(valor: object) -> str:
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, default=str)


class RepositorioSQLite:
    """Repositorio de escenarios y ejecuciones. Usar con ``with``."""

    def __init__(self, ruta: str | Path = RUTA_PREDETERMINADA) -> None:
        self.ruta = Path(ruta)
        if str(ruta) != ":memory:":
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._con = sqlite3.connect(str(ruta))
            self._con.row_factory = sqlite3.Row
            self._con.execute("PRAGMA foreign_keys = ON")
            resultado = self._con.execute("PRAGMA quick_check").fetchone()[0]
            if resultado != "ok":
                raise ErrorPersistencia(f"la base de datos está dañada: {resultado}")
            with self._con:
                self._con.executescript(_ESQUEMA)
        except sqlite3.DatabaseError as error:
            raise ErrorPersistencia(
                f"no se pudo abrir {self.ruta}: el archivo está dañado o no es SQLite ({error})"
            ) from error

    # -- ciclo de vida -----------------------------------------------------
    def cerrar(self) -> None:
        self._con.close()

    def __enter__(self) -> RepositorioSQLite:
        return self

    def __exit__(self, *_: object) -> None:
        self.cerrar()

    # -- escenarios ----------------------------------------------------------
    def guardar_escenario(self, escenario: Escenario) -> str:
        datos = escenario_a_dict(escenario)
        huella = huella_escenario(escenario)
        with self._con:
            self._con.execute(
                "INSERT OR REPLACE INTO escenarios (id, nombre, semilla, huella, fecha, datos)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (escenario.id, escenario.nombre, escenario.semilla, huella,
                 datetime.now().isoformat(timespec="seconds"), _json(datos)),
            )
        return escenario.id

    def cargar_escenario(self, id: str) -> Escenario:
        fila = self._con.execute("SELECT datos FROM escenarios WHERE id = ?", (id,)).fetchone()
        if fila is None:
            raise ErrorPersistencia(f"no existe el escenario {id!r}")
        return self._decodificar_escenario(fila["datos"], id)

    def listar_escenarios(self) -> list[dict[str, object]]:
        filas = self._con.execute(
            "SELECT id, nombre, semilla, fecha, datos FROM escenarios ORDER BY fecha DESC, id"
        ).fetchall()
        resultado = []
        for fila in filas:
            try:
                datos = json.loads(fila["datos"])
                totales = (len(datos["actividades"]), len(datos["recursos"]))
            except (ValueError, KeyError, TypeError):
                totales = ("?", "?")
            resultado.append({
                "id": fila["id"], "nombre": fila["nombre"], "semilla": fila["semilla"],
                "fecha": fila["fecha"], "actividades": totales[0], "recursos": totales[1],
            })
        return resultado

    def eliminar_escenario(self, id: str) -> bool:
        with self._con:
            cursor = self._con.execute("DELETE FROM escenarios WHERE id = ?", (id,))
        return cursor.rowcount > 0

    def escenario_de_ejecucion(self, ejecucion: Ejecucion) -> Escenario:
        """Instantánea exacta del escenario con el que se ejecutó."""
        fila = self._con.execute(
            "SELECT datos FROM instantaneas WHERE huella = ?", (ejecucion.escenario_huella,)
        ).fetchone()
        if fila is None:
            raise ErrorPersistencia(f"falta la instantánea del escenario de {ejecucion.id}")
        return self._decodificar_escenario(fila["datos"], ejecucion.escenario_id)

    @staticmethod
    def _decodificar_escenario(texto: str, id: str) -> Escenario:
        try:
            return escenario_desde_dict(json.loads(texto))
        except (ValueError, ErrorEscenario) as error:
            raise ErrorPersistencia(f"datos dañados del escenario {id!r}: {error}") from error

    # -- ejecuciones ---------------------------------------------------------
    def guardar_ejecucion(self, ejecucion: Ejecucion, escenario: Escenario) -> Ejecucion:
        """Guardar la ejecución y la instantánea del escenario en una sola transacción."""
        huella = huella_escenario(escenario)
        if huella != ejecucion.escenario_huella:
            raise ErrorPersistencia("el escenario no coincide con el usado en la ejecución")
        datos = ejecucion_a_dict(ejecucion)
        try:
            with self._con:
                self._con.execute(
                    "INSERT OR IGNORE INTO instantaneas (huella, datos) VALUES (?, ?)",
                    (huella, _json(escenario_a_dict(escenario))),
                )
                numero = self._con.execute(
                    "SELECT COALESCE(MAX(numero), 0) + 1 FROM ejecuciones"
                ).fetchone()[0]
                id = ejecucion.id or f"E{numero:03d}"
                self._con.execute(
                    "INSERT INTO ejecuciones (id, numero, fecha, algoritmo, escenario_id,"
                    " escenario_huella, semilla, estado, tiempo_segundos, parametros,"
                    " asignaciones, pendientes, metricas, reporte, aptitud, historial)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (id, numero, ejecucion.fecha, ejecucion.algoritmo, ejecucion.escenario_id,
                     huella, ejecucion.semilla, ejecucion.estado, ejecucion.tiempo_segundos,
                     _json(datos["parametros"]), _json(datos["asignaciones"]),
                     _json(datos["pendientes"]), _json(datos["metricas"]),
                     _json(datos["reporte"]),
                     _json(datos["aptitud"]) if datos["aptitud"] is not None else None,
                     _json(datos["historial"])),
                )
        except sqlite3.IntegrityError as error:
            raise ErrorPersistencia(f"no se pudo guardar la ejecución: {error}") from error
        return replace(ejecucion, id=id)

    def abrir_ejecucion(self, id: str) -> Ejecucion:
        fila = self._con.execute("SELECT * FROM ejecuciones WHERE id = ?", (id.strip().upper(),)).fetchone()
        if fila is None:
            raise ErrorPersistencia(f"no existe la ejecución {id!r}")
        try:
            aptitud = json.loads(fila["aptitud"]) if fila["aptitud"] is not None else None
            return Ejecucion(
                algoritmo=fila["algoritmo"],
                escenario_id=fila["escenario_id"],
                escenario_huella=fila["escenario_huella"],
                semilla=fila["semilla"],
                parametros=json.loads(fila["parametros"]),
                asignaciones=tuple(asignacion_desde_dict(a) for a in json.loads(fila["asignaciones"])),
                pendientes=tuple(tuple(p) for p in json.loads(fila["pendientes"])),
                metricas=json.loads(fila["metricas"]),
                reporte=json.loads(fila["reporte"]),
                tiempo_segundos=fila["tiempo_segundos"],
                aptitud=tuple(aptitud) if aptitud is not None else None,
                historial=tuple(tuple(h) for h in json.loads(fila["historial"])),
                id=fila["id"],
                fecha=fila["fecha"],
            )
        except (ValueError, TypeError) as error:
            raise ErrorPersistencia(f"datos dañados en la ejecución {id!r}: {error}") from error

    def listar_ejecuciones(self, escenario_id: str | None = None) -> list[dict[str, object]]:
        consulta = (
            "SELECT id, fecha, algoritmo, escenario_id, semilla, estado, tiempo_segundos"
            " FROM ejecuciones"
        )
        parametros: tuple[object, ...] = ()
        if escenario_id is not None:
            consulta += " WHERE escenario_id = ?"
            parametros = (escenario_id,)
        filas = self._con.execute(consulta + " ORDER BY numero", parametros).fetchall()
        return [dict(fila) for fila in filas]

    def eliminar_ejecucion(self, id: str) -> bool:
        with self._con:
            cursor = self._con.execute("DELETE FROM ejecuciones WHERE id = ?", (id.strip().upper(),))
        return cursor.rowcount > 0

    def exportar_ejecucion(self, id: str, ruta: str | Path) -> Path:
        ejecucion = self.abrir_ejecucion(id)
        datos = ejecucion_a_dict(ejecucion)
        datos["escenario"] = escenario_a_dict(self.escenario_de_ejecucion(ejecucion))
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        return ruta


def ids_validos(ids: Iterable[str]) -> bool:
    return all(re.fullmatch(r"E\d{3,}", i) for i in ids)
