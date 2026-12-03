from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter

from .excepciones import ValidacionError
from .greedy import ResultadoGreedy, planificar_greedy
from .metrics import MetricasPlanificacion, calcular_metricas
from .models import Asignacion, Escenario, _numero
from .rules_engine import MotorReglas


@dataclass(frozen=True, slots=True)
class ResultadoComparacion:
    inicial: MetricasPlanificacion
    genetico: MetricasPlanificacion
    ganador: str
    tiempo_inicial_segundos: float | None
    tiempo_genetico_segundos: float | None
    diferencia_costo: float
    diferencia_retraso_horas: float
    diferencia_pendientes: int

    def a_dict(self) -> dict[str, object]:
        return {
            "inicial": self.inicial.a_dict(),
            "genetico": self.genetico.a_dict(),
            "ganador": self.ganador,
            "tiempo_inicial_segundos": self.tiempo_inicial_segundos,
            "tiempo_genetico_segundos": self.tiempo_genetico_segundos,
            "diferencia_costo": self.diferencia_costo,
            "diferencia_retraso_horas": self.diferencia_retraso_horas,
            "diferencia_pendientes": self.diferencia_pendientes,
        }


def comparar_resultados(
    escenario: Escenario,
    asignaciones_iniciales: Iterable[Asignacion],
    asignaciones_geneticas: Iterable[Asignacion],
    *,
    tiempo_inicial_segundos: float | None = None,
    tiempo_genetico_segundos: float | None = None,
    motor: MotorReglas | None = None,
) -> ResultadoComparacion:
    """Comparar con las mismas reglas; diferencias = genético menos inicial."""
    if tiempo_inicial_segundos is not None:
        tiempo_inicial_segundos = _numero(tiempo_inicial_segundos, "tiempo_inicial_segundos")
    if tiempo_genetico_segundos is not None:
        tiempo_genetico_segundos = _numero(tiempo_genetico_segundos, "tiempo_genetico_segundos")
    inicial = calcular_metricas(escenario, asignaciones_iniciales, motor)
    genetico = calcular_metricas(escenario, asignaciones_geneticas, motor)
    # Un plan inválido nunca se declara ganador. El tiempo es informativo.
    if not inicial.factible and not genetico.factible:
        ganador = "NINGUNO"
    elif not inicial.factible:
        ganador = "GENETICO"
    elif not genetico.factible:
        ganador = "INICIAL"
    else:
        clave_inicial = (inicial.actividades_pendientes, inicial.retraso_total_horas, inicial.costo_total)
        clave_genetico = (genetico.actividades_pendientes, genetico.retraso_total_horas, genetico.costo_total)
        ganador = "EMPATE" if clave_inicial == clave_genetico else (
            "INICIAL" if clave_inicial < clave_genetico else "GENETICO"
        )
    return ResultadoComparacion(
        inicial, genetico, ganador, tiempo_inicial_segundos, tiempo_genetico_segundos,
        genetico.costo_total - inicial.costo_total,
        genetico.retraso_total_horas - inicial.retraso_total_horas,
        genetico.actividades_pendientes - inicial.actividades_pendientes,
    )


Algoritmo = Callable[[Escenario], Iterable[Asignacion] | ResultadoGreedy]


def _ejecutar(algoritmo: Algoritmo, escenario: Escenario):
    copia = deepcopy(escenario)
    inicio = perf_counter()
    resultado = algoritmo(copia)
    asignaciones = tuple(
        resultado.asignaciones if isinstance(resultado, ResultadoGreedy) else resultado
    )
    tiempo = perf_counter() - inicio
    if not all(isinstance(a, Asignacion) for a in asignaciones):
        raise ValidacionError("algoritmo", "debe devolver asignaciones o ResultadoGreedy")
    return asignaciones, tiempo


def comparar_algoritmos(
    escenario: Escenario,
    algoritmo_genetico: Algoritmo,
    algoritmo_inicial: Algoritmo = planificar_greedy,
    *,
    motor: MotorReglas | None = None,
) -> ResultadoComparacion:
    """Ejecutar ambos sobre copias independientes y evaluar el escenario original.

    El genético se recibe como función; su implementación pertenece a otra parte.
    La función adaptadora debe aplicar la semilla del escenario si usa azar.
    """
    if algoritmo_inicial is planificar_greedy and motor is not None:
        inicial, tiempo_inicial = _ejecutar(
            lambda copia: planificar_greedy(copia, motor=motor), escenario
        )
    else:
        inicial, tiempo_inicial = _ejecutar(algoritmo_inicial, escenario)
    genetico, tiempo_genetico = _ejecutar(algoritmo_genetico, escenario)
    return comparar_resultados(
        escenario, inicial, genetico,
        tiempo_inicial_segundos=tiempo_inicial,
        tiempo_genetico_segundos=tiempo_genetico, motor=motor,
    )
