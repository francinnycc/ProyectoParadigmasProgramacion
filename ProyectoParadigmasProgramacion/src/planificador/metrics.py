from collections.abc import Iterable
from dataclasses import asdict, dataclass

from .excepciones import ValidacionError
from .models import Asignacion, Escenario, EstadoActividad
from .rules_engine import MotorReglas


# Métricas comunes para los dos algoritmos
@dataclass(frozen=True, slots=True)
class MetricasPlanificacion:
    total_actividades: int
    actividades_asignadas: int
    actividades_pendientes: int
    costo_total: float
    retraso_total_horas: float
    actividades_retrasadas: int
    factible: bool
    total_incidencias: int

    def a_dict(self) -> dict[str, object]:
        return asdict(self)


def calcular_costo(escenario: Escenario, asignacion: Asignacion) -> float:
    """Recalcular el costo con el método polimórfico de cada recurso."""
    horas = (asignacion.fin - asignacion.inicio).total_seconds() / 3600
    total = 0.0
    for recurso_id in asignacion.recursos_ids:
        recurso = escenario.obtener_recurso(recurso_id)
        if recurso is None:
            raise ValidacionError("recursos_ids", f"recurso inexistente: {recurso_id}")
        total += recurso.calcular_costo(horas)
    return total


def calcular_metricas(
    escenario: Escenario,
    asignaciones: Iterable[Asignacion],
    motor: MotorReglas | None = None,
) -> MetricasPlanificacion:
    asignaciones = tuple(asignaciones)
    reporte = (motor if motor is not None else MotorReglas()).validar(
        escenario, asignaciones
    )
    objetivos = {
        actividad.id
        for actividad in escenario.actividades
        if actividad.estado in (EstadoActividad.PENDIENTE, EstadoActividad.ASIGNADA)
    }
    asignadas = objetivos.intersection(a.actividad_id for a in asignaciones)
    # Una referencia desconocida no tiene un costo calculable.
    # Se informa como entrada inválida en lugar de inventar un costo cero.
    costo = sum(calcular_costo(escenario, a) for a in asignaciones)
    return MetricasPlanificacion(
        len(objetivos),
        len(asignadas),
        len(objetivos - asignadas),
        costo,
        reporte.total_retraso_horas,
        len({p.actividad_id for p in reporte.penalizaciones}),
        reporte.factible,
        len(reporte.incidencias),
    )
