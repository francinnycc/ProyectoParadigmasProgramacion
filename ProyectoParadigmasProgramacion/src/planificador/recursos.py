from __future__ import annotations

from collections.abc import Iterable

from .excepciones import EntidadNoEncontradaError, IdDuplicadoError, ValidacionError
from .models import (
    EstadoRecurso,
    Intervalo,
    Recurso,
    TipoRecurso,
    _a_enum,
    _texto_no_vacio,
)


class GestorRecursos:

    def __init__(self, recursos: Iterable[Recurso] | None = None) -> None:
        self._recursos: dict[str, Recurso] = {}
        if recursos is None:
            return
        if isinstance(recursos, (str, bytes)) or not isinstance(recursos, Iterable):
            raise ValidacionError("recursos", "debe ser un iterable de Recurso")
        pendientes: dict[str, Recurso] = {}
        for recurso in recursos:
            if not isinstance(recurso, Recurso):
                raise ValidacionError("recurso", "debe ser Recurso")
            if recurso.id in pendientes or recurso.id in self._recursos:
                raise IdDuplicadoError(recurso.id)
            pendientes[recurso.id] = recurso
        self._recursos.update(pendientes)

    def registrar(self, recurso: Recurso) -> None:
        if not isinstance(recurso, Recurso):
            raise ValidacionError("recurso", "debe ser Recurso")
        if recurso.id in self._recursos:
            raise IdDuplicadoError(recurso.id)
        self._recursos[recurso.id] = recurso

    def consultar(self, id: str) -> Recurso:
        recurso = self._recursos.get(id)
        if recurso is None:
            raise EntidadNoEncontradaError("recurso", id)
        return recurso

    def obtener(self, id: str) -> Recurso | None:
        return self._recursos.get(id)

    def listar(
        self,
        *,
        activos: bool | None = None,
        tipo: TipoRecurso | str | None = None,
        habilidad: str | None = None,
    ) -> tuple[Recurso, ...]:
        resultado = tuple(
            sorted(self._recursos.values(), key=lambda recurso: recurso.id)
        )
        if activos is not None:
            resultado = tuple(
                recurso for recurso in resultado if recurso.esta_activo() is activos
            )
        if tipo is not None:
            tipo_enum = _a_enum(TipoRecurso, tipo, "tipo")
            resultado = tuple(
                recurso for recurso in resultado if recurso.tipo is tipo_enum
            )
        if habilidad is not None:
            hab = _texto_no_vacio(habilidad, "habilidad")
            resultado = tuple(
                recurso for recurso in resultado if hab in recurso.habilidades
            )
        return resultado

    def editar(
        self,
        id: str,
        *,
        nombre: str | None = None,
        capacidad: int | None = None,
        disponibilidad: Iterable[Intervalo] | None = None,
        costo_por_hora: float | None = None,
        habilidades: Iterable[str] | None = None,
        estado: EstadoRecurso | str | None = None,
    ) -> Recurso:
        actual = self.consultar(id)
        copia = type(actual)(
            id=actual.id,
            nombre=actual.nombre if nombre is None else nombre,
            capacidad=actual.capacidad if capacidad is None else capacidad,
            disponibilidad=(
                actual.disponibilidad
                if disponibilidad is None
                else disponibilidad
            ),
            costo_por_hora=(
                actual.costo_por_hora
                if costo_por_hora is None
                else costo_por_hora
            ),
            habilidades=(
                actual.habilidades if habilidades is None else habilidades
            ),
            estado=actual.estado if estado is None else estado,
        )
        self._recursos[actual.id] = copia
        return copia

    def desactivar(self, id: str) -> None:
        self.editar(id, estado=EstadoRecurso.INACTIVO)

    def disponibles_para_nueva_asignacion(self) -> tuple[Recurso, ...]:
        return tuple(
            sorted(
                (
                    recurso
                    for recurso in self._recursos.values()
                    if recurso.esta_activo()
                ),
                key=lambda recurso: recurso.id,
            )
        )
