from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, IntEnum
from math import isfinite
from types import MappingProxyType
from typing import TypeVar

from .excepciones import (
    AutorreferenciaError,
    CicloDependenciasError,
    DependenciaInexistenteError,
    IdDuplicadoError,
    EntidadNoEncontradaError,
    ValidacionError,
)

_E = TypeVar("_E", bound=Enum)


class TipoRecurso(str, Enum):

    HUMANO = "HUMANO"
    EQUIPO = "EQUIPO"
    UNIDAD_OPERATIVA = "UNIDAD_OPERATIVA"


class Prioridad(IntEnum):

    BAJA = 1
    MEDIA = 2
    ALTA = 3
    CRITICA = 4


class EstadoActividad(str, Enum):

    PENDIENTE = "PENDIENTE"
    ASIGNADA = "ASIGNADA"
    COMPLETADA = "COMPLETADA"
    CANCELADA = "CANCELADA"


class EstadoRecurso(str, Enum):

    ACTIVO = "ACTIVO"
    INACTIVO = "INACTIVO"


def _a_enum(enum_cls: type[_E], valor: object, campo: str) -> _E:
    if isinstance(valor, enum_cls):
        return valor
    if isinstance(valor, str):
        encontrado = enum_cls.__members__.get(valor.strip().upper())
        if encontrado is not None:
            return encontrado
    try:
        return enum_cls(valor)
    except (TypeError, ValueError) as exc:
        raise ValidacionError(
            campo, f"valor inválido {valor!r} para {enum_cls.__name__}"
        ) from exc


def _texto_no_vacio(valor: object, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ValidacionError(campo, "debe ser una cadena no vacía")
    return valor.strip()


def _entero(valor: object, campo: str, minimo: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise ValidacionError(campo, f"debe ser un entero >= {minimo}")
    return valor


def _numero(valor: object, campo: str, minimo: float = 0.0) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValidacionError(campo, "debe ser un número")
    numero = float(valor)
    if not isfinite(numero) or numero < minimo:
        raise ValidacionError(campo, f"debe ser finito y >= {minimo}")
    return numero


def _datetime(valor: object, campo: str) -> datetime:
    if not isinstance(valor, datetime):
        raise ValidacionError(campo, "debe ser datetime")
    return valor


def _intervalo(valor: object, campo: str = "intervalo") -> Intervalo:
    if not isinstance(valor, Intervalo):
        raise ValidacionError(campo, "debe ser Intervalo")
    return valor


def _habilidades(
    valor: object, campo: str, *, obligatorio: bool = True
) -> frozenset[str]:
    if isinstance(valor, (str, bytes)) or not isinstance(valor, Iterable):
        raise ValidacionError(campo, "debe ser un iterable de cadenas")
    resultado = frozenset(_texto_no_vacio(item, campo) for item in valor)
    if obligatorio and not resultado:
        raise ValidacionError(campo, "no puede estar vacío")
    return resultado


def _ids(valor: object, campo: str) -> frozenset[str]:
    if isinstance(valor, (str, bytes)) or not isinstance(valor, Iterable):
        raise ValidacionError(campo, "debe ser un iterable de IDs")
    return frozenset(_texto_no_vacio(item, campo) for item in valor)


def _duracion(valor: object) -> timedelta:
    if isinstance(valor, timedelta):
        duracion = valor
    elif isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValidacionError("duracion", "debe ser timedelta o número de horas")
    else:
        horas = float(valor)
        if not isfinite(horas):
            raise ValidacionError("duracion", "debe ser finita")
        try:
            duracion = timedelta(hours=horas)
        except OverflowError as exc:
            raise ValidacionError("duracion", "valor fuera de rango") from exc
    if duracion <= timedelta(0):
        raise ValidacionError("duracion", "debe ser mayor que cero")
    return duracion


def _validar_grafo(actividades: Mapping[str, Actividad]) -> None:
    for actividad in actividades.values():
        for dependencia in actividad.dependencias:
            if dependencia == actividad.id:
                raise AutorreferenciaError(actividad.id)
            if dependencia not in actividades:
                raise DependenciaInexistenteError(actividad.id, dependencia)

    visitadas: set[str] = set()
    en_ruta: set[str] = set()
    ruta: list[str] = []

    def visitar(id_actual: str) -> None:
        if id_actual in en_ruta:
            inicio = ruta.index(id_actual)
            raise CicloDependenciasError([*ruta[inicio:], id_actual])
        if id_actual in visitadas:
            return
        en_ruta.add(id_actual)
        ruta.append(id_actual)
        for dependencia in sorted(actividades[id_actual].dependencias):
            visitar(dependencia)
        ruta.pop()
        en_ruta.remove(id_actual)
        visitadas.add(id_actual)

    for id_actual in sorted(actividades):
        visitar(id_actual)


def _orden_topologico(actividades: Mapping[str, Actividad]) -> tuple[str, ...]:
    _validar_grafo(actividades)
    pendientes = {
        id_actual: len(actividad.dependencias)
        for id_actual, actividad in actividades.items()
    }
    dependientes: dict[str, list[str]] = {id_actual: [] for id_actual in actividades}
    for id_actual, actividad in actividades.items():
        for dependencia in actividad.dependencias:
            dependientes[dependencia].append(id_actual)

    listos = sorted(id_actual for id_actual, grado in pendientes.items() if grado == 0)
    orden: list[str] = []
    while listos:
        actual = listos.pop(0)
        orden.append(actual)
        for hijo in sorted(dependientes[actual]):
            pendientes[hijo] -= 1
            if pendientes[hijo] == 0:
                listos.append(hijo)
                listos.sort()
    return tuple(orden)


@dataclass(frozen=True, slots=True)
class Intervalo:

    inicio: datetime
    fin: datetime

    def __post_init__(self) -> None:
        inicio = _datetime(self.inicio, "inicio")
        fin = _datetime(self.fin, "fin")
        try:
            if inicio >= fin:
                raise ValidacionError("intervalo", "inicio debe ser menor que fin")
        except TypeError as exc:
            raise ValidacionError(
                "intervalo", "inicio y fin deben ser comparables"
            ) from exc
        object.__setattr__(self, "inicio", inicio)
        object.__setattr__(self, "fin", fin)

    @property
    def duracion(self) -> timedelta:
        return self.fin - self.inicio

    def contiene(self, otro: Intervalo) -> bool:
        otro = _intervalo(otro, "otro")
        return self.inicio <= otro.inicio and otro.fin <= self.fin

    def se_solapa(self, otro: Intervalo) -> bool:
        otro = _intervalo(otro, "otro")
        return self.inicio < otro.fin and otro.inicio < self.fin


class Recurso(ABC):

    __slots__ = (
        "_id",
        "_nombre",
        "_capacidad",
        "_disponibilidad",
        "_costo_por_hora",
        "_habilidades",
        "_estado",
    )

    def __init__(
        self,
        id: str,
        nombre: str,
        capacidad: int,
        disponibilidad: Iterable[Intervalo],
        costo_por_hora: float,
        habilidades: Iterable[str],
        estado: EstadoRecurso | str = EstadoRecurso.ACTIVO,
    ) -> None:
        self.id = id
        self.nombre = nombre
        self.capacidad = capacidad
        self.disponibilidad = disponibilidad
        self.costo_por_hora = costo_por_hora
        self.habilidades = habilidades
        self.estado = estado

    @property
    def id(self) -> str:
        return self._id

    @id.setter
    def id(self, valor: str) -> None:
        self._id = _texto_no_vacio(valor, "id")

    @property
    def nombre(self) -> str:
        return self._nombre

    @nombre.setter
    def nombre(self, valor: str) -> None:
        self._nombre = _texto_no_vacio(valor, "nombre")

    @property
    @abstractmethod
    def tipo(self) -> TipoRecurso:
        pass

    @property
    def capacidad(self) -> int:
        return self._capacidad

    @capacidad.setter
    def capacidad(self, valor: int) -> None:
        self._capacidad = _entero(valor, "capacidad", 1)

    @property
    def disponibilidad(self) -> tuple[Intervalo, ...]:
        return self._disponibilidad

    @disponibilidad.setter
    def disponibilidad(self, valor: Iterable[Intervalo]) -> None:
        if isinstance(valor, (str, bytes)) or not isinstance(valor, Iterable):
            raise ValidacionError(
                "disponibilidad", "debe ser un iterable de Intervalo"
            )
        self._disponibilidad = tuple(
            _intervalo(item, "disponibilidad") for item in valor
        )

    @property
    def costo_por_hora(self) -> float:
        return self._costo_por_hora

    @costo_por_hora.setter
    def costo_por_hora(self, valor: float) -> None:
        self._costo_por_hora = _numero(valor, "costo_por_hora", 0.0)

    @property
    def habilidades(self) -> frozenset[str]:
        return self._habilidades

    @habilidades.setter
    def habilidades(self, valor: Iterable[str]) -> None:
        self._habilidades = _habilidades(valor, "habilidades")

    @property
    def estado(self) -> EstadoRecurso:
        return self._estado

    @estado.setter
    def estado(self, valor: EstadoRecurso | str) -> None:
        self._estado = _a_enum(EstadoRecurso, valor, "estado")

    def esta_activo(self) -> bool:
        return self.estado is EstadoRecurso.ACTIVO

    def cubre(self, intervalo: Intervalo) -> bool:
        intervalo = _intervalo(intervalo, "intervalo")
        return self.esta_activo() and any(
            periodo.contiene(intervalo) for periodo in self._disponibilidad
        )

    def tiene_habilidades(self, requeridas: Iterable[str]) -> bool:
        if isinstance(requeridas, (str, bytes)) or not isinstance(requeridas, Iterable):
            raise ValidacionError(
                "requeridas", "debe ser un iterable de cadenas"
            )
        return all(
            _texto_no_vacio(habilidad, "requeridas") in self._habilidades
            for habilidad in requeridas
        )

    @staticmethod
    def _validar_horas(horas: float) -> float:
        return _numero(horas, "horas", 0.0)

    def _costo_base(self, horas: float) -> float:
        return self._costo_por_hora * horas

    def costo_de(self, horas: float) -> float:
        return self.calcular_costo(horas)

    @abstractmethod
    def calcular_costo(self, horas: float) -> float:
        pass

    @property
    @abstractmethod
    def descripcion(self) -> str:
        pass

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(id={self.id!r}, nombre={self.nombre!r}, "
            f"tipo={self.tipo.value!r})"
        )


class RecursoHumano(Recurso):

    __slots__ = ()

    @property
    def tipo(self) -> TipoRecurso:
        return TipoRecurso.HUMANO

    def calcular_costo(self, horas: float) -> float:
        horas = self._validar_horas(horas)
        return self._costo_base(horas) * 1.10

    @property
    def descripcion(self) -> str:
        return (
            f"{self.nombre} (humano; habilidades: "
            f"{', '.join(sorted(self.habilidades))})"
        )


class RecursoEquipo(Recurso):

    __slots__ = ()

    @property
    def tipo(self) -> TipoRecurso:
        return TipoRecurso.EQUIPO

    def calcular_costo(self, horas: float) -> float:
        horas = self._validar_horas(horas)
        return self._costo_base(horas) * 1.05

    @property
    def descripcion(self) -> str:
        return f"{self.nombre} (equipo; capacidad: {self.capacidad})"


class UnidadOperativa(Recurso):

    __slots__ = ()

    @property
    def tipo(self) -> TipoRecurso:
        return TipoRecurso.UNIDAD_OPERATIVA

    def calcular_costo(self, horas: float) -> float:
        horas = self._validar_horas(horas)
        return self._costo_base(horas) * 1.20

    @property
    def descripcion(self) -> str:
        return f"{self.nombre} (unidad operativa; plazas: {self.capacidad})"


class Actividad:

    __slots__ = (
        "_id",
        "_descripcion",
        "_duracion",
        "_prioridad",
        "_inicio_permitido",
        "_fecha_limite",
        "_cantidad_recursos",
        "_habilidades_requeridas",
        "_dependencias",
        "_estado",
    )

    def __init__(
        self,
        id: str,
        descripcion: str,
        duracion: timedelta | int | float,
        prioridad: Prioridad | int | str,
        inicio_permitido: datetime,
        fecha_limite: datetime,
        cantidad_recursos: int,
        habilidades_requeridas: Iterable[str] = (),
        dependencias: Iterable[str] = (),
        estado: EstadoActividad | str = EstadoActividad.PENDIENTE,
    ) -> None:
        self.id = id
        self.descripcion = descripcion
        self.duracion = duracion
        self.prioridad = prioridad
        self.inicio_permitido = inicio_permitido
        self.fecha_limite = fecha_limite
        self.cantidad_recursos = cantidad_recursos
        self.habilidades_requeridas = habilidades_requeridas
        self.dependencias = dependencias
        self.estado = estado

    @property
    def id(self) -> str:
        return self._id

    @id.setter
    def id(self, valor: str) -> None:
        self._id = _texto_no_vacio(valor, "id")

    @property
    def descripcion(self) -> str:
        return self._descripcion

    @descripcion.setter
    def descripcion(self, valor: str) -> None:
        self._descripcion = _texto_no_vacio(valor, "descripcion")

    @property
    def duracion(self) -> timedelta:
        return self._duracion

    @duracion.setter
    def duracion(self, valor: timedelta | int | float) -> None:
        self._duracion = _duracion(valor)

    @property
    def horas(self) -> float:
        return self._duracion.total_seconds() / 3600

    @property
    def prioridad(self) -> Prioridad:
        return self._prioridad

    @prioridad.setter
    def prioridad(self, valor: Prioridad | int | str) -> None:
        self._prioridad = _a_enum(Prioridad, valor, "prioridad")

    @property
    def inicio_permitido(self) -> datetime:
        return self._inicio_permitido

    @inicio_permitido.setter
    def inicio_permitido(self, valor: datetime) -> None:
        inicio = _datetime(valor, "inicio_permitido")
        if hasattr(self, "_fecha_limite"):
            try:
                if inicio >= self._fecha_limite:
                    raise ValidacionError(
                        "inicio_permitido", "debe ser anterior a fecha_limite"
                    )
            except TypeError as exc:
                raise ValidacionError(
                    "inicio_permitido", "fechas no comparables"
                ) from exc
        self._inicio_permitido = inicio

    @property
    def fecha_limite(self) -> datetime:
        return self._fecha_limite

    @fecha_limite.setter
    def fecha_limite(self, valor: datetime) -> None:
        limite = _datetime(valor, "fecha_limite")
        if hasattr(self, "_inicio_permitido"):
            try:
                if limite <= self._inicio_permitido:
                    raise ValidacionError(
                        "fecha_limite", "debe ser posterior a inicio_permitido"
                    )
            except TypeError as exc:
                raise ValidacionError("fecha_limite", "fechas no comparables") from exc
        self._fecha_limite = limite

    @property
    def cantidad_recursos(self) -> int:
        return self._cantidad_recursos

    @cantidad_recursos.setter
    def cantidad_recursos(self, valor: int) -> None:
        self._cantidad_recursos = _entero(valor, "cantidad_recursos", 1)

    @property
    def habilidades_requeridas(self) -> frozenset[str]:
        return self._habilidades_requeridas

    @habilidades_requeridas.setter
    def habilidades_requeridas(self, valor: Iterable[str]) -> None:
        self._habilidades_requeridas = _habilidades(
            valor, "habilidades_requeridas", obligatorio=False
        )

    @property
    def dependencias(self) -> frozenset[str]:
        return self._dependencias

    @dependencias.setter
    def dependencias(self, valor: Iterable[str]) -> None:
        dependencias = _ids(valor, "dependencias")
        if hasattr(self, "_id") and self._id in dependencias:
            raise AutorreferenciaError(self._id)
        self._dependencias = dependencias

    @property
    def estado(self) -> EstadoActividad:
        return self._estado

    @estado.setter
    def estado(self, valor: EstadoActividad | str) -> None:
        self._estado = _a_enum(EstadoActividad, valor, "estado")

    def esta_pendiente(self) -> bool:
        return self.estado is EstadoActividad.PENDIENTE

    def __repr__(self) -> str:
        return (
            f"Actividad(id={self.id!r}, prioridad={self.prioridad.name!r}, "
            f"estado={self.estado.value!r})"
        )


@dataclass(frozen=True, slots=True)
class Asignacion:

    actividad_id: str
    recursos_ids: tuple[str, ...]
    inicio: datetime
    fin: datetime
    costo: float

    def __post_init__(self) -> None:
        actividad_id = _texto_no_vacio(self.actividad_id, "actividad_id")
        if isinstance(self.recursos_ids, (str, bytes)) or not isinstance(
            self.recursos_ids, Iterable
        ):
            raise ValidacionError("recursos_ids", "debe ser un iterable de IDs")
        recursos_ids = tuple(
            _texto_no_vacio(item, "recursos_ids") for item in self.recursos_ids
        )
        if not recursos_ids:
            raise ValidacionError("recursos_ids", "no puede estar vacío")
        Intervalo(self.inicio, self.fin)
        costo = _numero(self.costo, "costo", 0.0)
        object.__setattr__(self, "actividad_id", actividad_id)
        object.__setattr__(self, "recursos_ids", recursos_ids)
        object.__setattr__(self, "costo", costo)

    @property
    def intervalo(self) -> Intervalo:
        return Intervalo(self.inicio, self.fin)


class Escenario:

    __slots__ = (
        "_id",
        "_nombre",
        "_semilla",
        "_configuracion",
        "_recursos",
        "_actividades",
    )

    def __init__(
        self,
        id: str,
        nombre: str,
        semilla: int | None = None,
        configuracion: Mapping[str, object] | None = None,
    ) -> None:
        self._id = _texto_no_vacio(id, "id")
        self._nombre = _texto_no_vacio(nombre, "nombre")
        if semilla is not None and (
            isinstance(semilla, bool) or not isinstance(semilla, int)
        ):
            raise ValidacionError("semilla", "debe ser int o None")
        self._semilla = semilla
        if configuracion is None:
            self._configuracion = {}
        elif isinstance(configuracion, Mapping):
            self._configuracion = dict(configuracion)
        else:
            raise ValidacionError("configuracion", "debe ser un mapping")
        self._recursos: dict[str, Recurso] = {}
        self._actividades: dict[str, Actividad] = {}

    @property
    def id(self) -> str:
        return self._id

    @property
    def nombre(self) -> str:
        return self._nombre

    @property
    def semilla(self) -> int | None:
        return self._semilla

    @property
    def configuracion(self) -> Mapping[str, object]:
        return MappingProxyType(self._configuracion)

    @property
    def recursos(self) -> tuple[Recurso, ...]:
        return tuple(sorted(self._recursos.values(), key=lambda recurso: recurso.id))

    @property
    def actividades(self) -> tuple[Actividad, ...]:
        return tuple(
            sorted(self._actividades.values(), key=lambda actividad: actividad.id)
        )

    def agregar_recurso(self, recurso: Recurso) -> None:
        if not isinstance(recurso, Recurso):
            raise ValidacionError("recurso", "debe ser Recurso")
        if recurso.id in self._recursos:
            raise IdDuplicadoError(recurso.id)
        self._recursos[recurso.id] = recurso

    def consultar_recurso(self, id: str) -> Recurso:
        recurso = self._recursos.get(id)
        if recurso is None:
            raise EntidadNoEncontradaError("recurso", id)
        return recurso

    def obtener_recurso(self, id: str) -> Recurso | None:
        return self._recursos.get(id)

    def agregar_actividad(self, actividad: Actividad) -> None:
        if not isinstance(actividad, Actividad):
            raise ValidacionError("actividad", "debe ser Actividad")
        if actividad.id in self._actividades:
            raise IdDuplicadoError(actividad.id)
        candidatas = {**self._actividades, actividad.id: actividad}
        _validar_grafo(candidatas)
        self._actividades[actividad.id] = actividad

    def consultar_actividad(self, id: str) -> Actividad:
        actividad = self._actividades.get(id)
        if actividad is None:
            raise EntidadNoEncontradaError("actividad", id)
        return actividad

    def obtener_actividad(self, id: str) -> Actividad | None:
        return self._actividades.get(id)

    def resumen(self) -> dict[str, object]:
        return {
            "id": self._id,
            "nombre": self._nombre,
            "semilla": self._semilla,
            "total_recursos": len(self._recursos),
            "total_actividades": len(self._actividades),
            "recursos_activos": sum(
                1 for recurso in self._recursos.values() if recurso.esta_activo()
            ),
            "por_prioridad": {
                prioridad.name: sum(
                    1
                    for actividad in self._actividades.values()
                    if actividad.prioridad is prioridad
                )
                for prioridad in Prioridad
            },
            "total_dependencias": sum(
                len(actividad.dependencias)
                for actividad in self._actividades.values()
            ),
        }
