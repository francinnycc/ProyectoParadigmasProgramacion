from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from .excepciones import (
    EntidadNoEncontradaError,
    IdDuplicadoError,
    OperacionNoPermitidaError,
    ValidacionError,
)
from .models import (
    Actividad,
    EstadoActividad,
    Prioridad,
    _a_enum,
    _orden_topologico,
    _validar_grafo,
)


class GestorActividades:

    def __init__(self, actividades: Iterable[Actividad] | None = None) -> None:
        self._actividades: dict[str, Actividad] = {}
        if actividades is None:
            return
        if isinstance(actividades, (str, bytes)) or not isinstance(
            actividades, Iterable
        ):
            raise ValidacionError("actividades", "debe ser un iterable de Actividad")
        pendientes: dict[str, Actividad] = {}
        for actividad in actividades:
            if not isinstance(actividad, Actividad):
                raise ValidacionError("actividad", "debe ser Actividad")
            if actividad.id in pendientes or actividad.id in self._actividades:
                raise IdDuplicadoError(actividad.id)
            pendientes[actividad.id] = actividad
        _validar_grafo({**self._actividades, **pendientes})
        self._actividades.update(pendientes)

    def registrar(self, actividad: Actividad) -> None:
        if not isinstance(actividad, Actividad):
            raise ValidacionError("actividad", "debe ser Actividad")
        if actividad.id in self._actividades:
            raise IdDuplicadoError(actividad.id)
        candidatas = {**self._actividades, actividad.id: actividad}
        _validar_grafo(candidatas)
        self._actividades[actividad.id] = actividad

    def consultar(self, id: str) -> Actividad:
        actividad = self._actividades.get(id)
        if actividad is None:
            raise EntidadNoEncontradaError("actividad", id)
        return actividad

    def obtener(self, id: str) -> Actividad | None:
        return self._actividades.get(id)

    def listar(
        self,
        *,
        prioridad: Prioridad | int | str | None = None,
        estado: EstadoActividad | str | None = None,
    ) -> tuple[Actividad, ...]:
        resultado = tuple(
            sorted(self._actividades.values(), key=lambda actividad: actividad.id)
        )
        if prioridad is not None:
            prioridad_enum = _a_enum(Prioridad, prioridad, "prioridad")
            resultado = tuple(
                actividad
                for actividad in resultado
                if actividad.prioridad is prioridad_enum
            )
        if estado is not None:
            estado_enum = _a_enum(EstadoActividad, estado, "estado")
            resultado = tuple(
                actividad
                for actividad in resultado
                if actividad.estado is estado_enum
            )
        return resultado

    def editar(
        self,
        id: str,
        *,
        descripcion: str | None = None,
        duracion: timedelta | int | float | None = None,
        prioridad: Prioridad | int | str | None = None,
        inicio_permitido: datetime | None = None,
        fecha_limite: datetime | None = None,
        cantidad_recursos: int | None = None,
        habilidades_requeridas: Iterable[str] | None = None,
        dependencias: Iterable[str] | None = None,
        estado: EstadoActividad | str | None = None,
    ) -> Actividad:
        actual = self.consultar(id)
        copia = type(actual)(
            id=actual.id,
            descripcion=(
                actual.descripcion if descripcion is None else descripcion
            ),
            duracion=actual.duracion if duracion is None else duracion,
            prioridad=actual.prioridad if prioridad is None else prioridad,
            inicio_permitido=(
                actual.inicio_permitido
                if inicio_permitido is None
                else inicio_permitido
            ),
            fecha_limite=(
                actual.fecha_limite if fecha_limite is None else fecha_limite
            ),
            cantidad_recursos=(
                actual.cantidad_recursos
                if cantidad_recursos is None
                else cantidad_recursos
            ),
            habilidades_requeridas=(
                actual.habilidades_requeridas
                if habilidades_requeridas is None
                else habilidades_requeridas
            ),
            dependencias=(
                actual.dependencias if dependencias is None else dependencias
            ),
            estado=actual.estado if estado is None else estado,
        )
        candidatas = {**self._actividades, actual.id: copia}
        _validar_grafo(candidatas)
        self._actividades[actual.id] = copia
        return copia

    def eliminar(self, id: str) -> None:
        actual = self.consultar(id)
        if not actual.esta_pendiente():
            raise OperacionNoPermitidaError(
                f"No se puede eliminar una actividad en estado {actual.estado.value!r}",
                "estado",
            )
        dependientes = tuple(
            sorted(
                actividad.id
                for actividad in self._actividades.values()
                if id in actividad.dependencias
            )
        )
        if dependientes:
            raise OperacionNoPermitidaError(
                f"Actividades dependientes: {', '.join(dependientes)}",
                "dependencias",
            )
        del self._actividades[id]

    def orden_topologico(self) -> tuple[str, ...]:
        return _orden_topologico(self._actividades)
