"""Función objetivo compartida con la comparación de planificaciones."""

from .metrics import MetricasPlanificacion

Fitness = tuple[int, float, float]


def calcular_fitness(metricas: MetricasPlanificacion) -> Fitness | None:
    """Minimizar pendientes, luego horas de retraso y finalmente costo."""
    if not metricas.factible:
        return None
    return (
        metricas.actividades_pendientes,
        metricas.retraso_total_horas,
        metricas.costo_total,
    )
