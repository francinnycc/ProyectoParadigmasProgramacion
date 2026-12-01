from __future__ import annotations

from collections.abc import Sequence


class ValidacionError(Exception):

    def __init__(self, campo: str, motivo: str) -> None:
        self.campo = campo
        self.motivo = motivo
        super().__init__(f"{campo}: {motivo}")


class IdDuplicadoError(ValidacionError):

    def __init__(self, id: str) -> None:
        self.id = id
        super().__init__("id", f"ID duplicado: {id!r}")


class EntidadNoEncontradaError(ValidacionError):

    def __init__(self, entidad: str, id: str) -> None:
        self.entidad = entidad
        self.id = id
        super().__init__("id", f"No existe {entidad} con id {id!r}")


class DependenciaInexistenteError(EntidadNoEncontradaError):

    def __init__(self, actividad_id: str, dependencia_id: str) -> None:
        self.actividad_id = actividad_id
        super().__init__(f"dependencia de {actividad_id!r}", dependencia_id)


class AutorreferenciaError(ValidacionError):

    def __init__(self, actividad_id: str) -> None:
        self.actividad_id = actividad_id
        super().__init__(
            "dependencias",
            f"La actividad {actividad_id!r} no puede depender de sí misma",
        )


class CicloDependenciasError(ValidacionError):

    def __init__(self, cadena: Sequence[str]) -> None:
        self.cadena = tuple(cadena)
        self.cadena_texto = " -> ".join(self.cadena)
        super().__init__(
            "dependencias", f"Ciclo de dependencias: {self.cadena_texto}"
        )


class OperacionNoPermitidaError(ValidacionError):

    def __init__(self, motivo: str, campo: str = "operacion") -> None:
        super().__init__(campo, motivo)
