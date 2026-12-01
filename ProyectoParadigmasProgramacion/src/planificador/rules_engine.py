from collections.abc import Iterable

from .models import Asignacion, Escenario
from .reports import ReporteValidacion
from .validators import (
    REGLAS_PREDETERMINADAS,
    ContextoValidacion,
    Regla,
    retrasos,
)


class MotorReglas:
    def __init__(self, reglas_adicionales: Iterable[Regla] = ()) -> None:
        self._reglas = (*REGLAS_PREDETERMINADAS, *reglas_adicionales)

    # Validar la planificación
    def validar(
        self,
        escenario: Escenario,
        asignaciones: Iterable[Asignacion],
    ) -> ReporteValidacion:
        contexto = ContextoValidacion(escenario, tuple(asignaciones))

        incidencias = tuple(
            incidencia
            for regla in self._reglas
            for incidencia in regla(contexto)
        )
        penalizaciones = tuple(retrasos(contexto))

        return ReporteValidacion(incidencias, penalizaciones)

    # Validar una propuesta sin modificar el plan
    def validar_asignacion(
        self,
        escenario: Escenario,
        candidata: Asignacion,
        existentes: Iterable[Asignacion] = (),
    ) -> ReporteValidacion:
        return self.validar(escenario, (*existentes, candidata))
