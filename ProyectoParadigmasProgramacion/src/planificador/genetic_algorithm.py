"""Planificación mediante evolución de órdenes y preferencias de asignación."""

from argparse import ArgumentParser
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from random import Random

from .excepciones import ValidacionError
from .fitness import Fitness, calcular_fitness
from .greedy import PlanificadorGreedy, ResultadoGreedy, ordenar_actividades, planificar_greedy
from .models import (
    Actividad, Asignacion, Escenario, Intervalo, RecursoHumano, _entero, _numero,
)
from .operators import Cromosoma, Gen, cruzar, mutar, seleccionar
from .rules_engine import MotorReglas


@dataclass(frozen=True, slots=True)
class ConfiguracionGenetica:
    poblacion: int = 24
    generaciones: int = 30
    prob_cruce: float = 0.85
    prob_mutacion: float = 0.20
    elite: int = 1
    semilla: int | None = None

    def __post_init__(self) -> None:
        _entero(self.poblacion, "poblacion", 2)
        _entero(self.generaciones, "generaciones", 0)
        _entero(self.elite, "elite", 1)
        if self.elite >= self.poblacion:
            raise ValidacionError("elite", "debe ser menor que la población")
        for campo in ("prob_cruce", "prob_mutacion"):
            if _numero(getattr(self, campo), campo) > 1:
                raise ValidacionError(campo, "debe estar entre 0 y 1")
        if self.semilla is not None and type(self.semilla) is not int:
            raise ValidacionError("semilla", "debe ser un entero o None")


@dataclass(frozen=True, slots=True)
class ResultadoGenetico:
    cromosoma: Cromosoma
    plan: ResultadoGreedy
    historial: tuple[Fitness, ...]

    @property
    def asignaciones(self) -> tuple[Asignacion, ...]:
        return self.plan.asignaciones

    def __iter__(self):
        """Permitir el uso directo con comparar_algoritmos."""
        return iter(self.asignaciones)


def planificar_genetico(
    escenario: Escenario,
    configuracion: ConfiguracionGenetica | None = None,
    *,
    existentes: Iterable[Asignacion] = (),
    motor: MotorReglas | None = None,
) -> ResultadoGenetico:
    config = configuracion if configuracion is not None else ConfiguracionGenetica()
    azar = Random(escenario.semilla if config.semilla is None else config.semilla)
    decodificador = PlanificadorGreedy(motor)
    previas = tuple(existentes)
    ya_asignadas = {a.actividad_id for a in previas}
    base = tuple(Gen(a.id) for a in ordenar_actividades(
        a for a in escenario.actividades
        if a.esta_pendiente() and a.id not in ya_asignadas
    ))

    # El constructor respeta precedencias y omite asignaciones que no pasan las reglas.
    cache: dict[Cromosoma, tuple[Fitness, ResultadoGreedy] | None] = {}

    def evaluar(cromosoma: Cromosoma) -> Fitness | None:
        if cromosoma not in cache:
            plan = decodificador.planificar(
                escenario, previas,
                orden=tuple(gen.actividad_id for gen in cromosoma),
                preferir_costo=frozenset(
                    gen.actividad_id for gen in cromosoma if gen.preferir_costo
                ),
            )
            fitness = calcular_fitness(plan.metricas)
            cache[cromosoma] = (fitness, plan) if fitness is not None else None
        evaluacion = cache[cromosoma]
        return evaluacion[0] if evaluacion is not None else None

    poblacion: list[tuple[Fitness, Cromosoma]] = []
    for indice in range(config.poblacion):
        cromosoma = base if indice == 0 else tuple(
            Gen(gen.actividad_id, azar.choice((True, False)))
            for gen in azar.sample(base, len(base))
        )
        fitness = evaluar(cromosoma)
        if fitness is not None:
            poblacion.append((fitness, cromosoma))
    if not poblacion:
        raise ValidacionError("poblacion", "no se encontró una planificación factible")

    poblacion.sort(key=lambda individuo: individuo[0])
    historial = [poblacion[0][0]]
    for _ in range(config.generaciones):
        siguiente = poblacion[:config.elite]
        while len(siguiente) < config.poblacion:
            primero = seleccionar(poblacion, azar)
            hijo = primero
            if azar.random() < config.prob_cruce:
                hijo = cruzar(primero, seleccionar(poblacion, azar), azar)
            if azar.random() < config.prob_mutacion:
                hijo = mutar(hijo, azar)
            fitness = evaluar(hijo)
            if fitness is None:
                # Descartar al hijo inválido y conservar un progenitor factible.
                hijo = primero
                fitness = evaluar(primero)
            siguiente.append((fitness, hijo))
        poblacion = sorted(siguiente, key=lambda individuo: individuo[0])
        historial.append(poblacion[0][0])

    _, ganador = poblacion[0]
    evaluacion = cache[ganador]
    assert evaluacion is not None
    _, plan = evaluacion
    return ResultadoGenetico(ganador, plan, tuple(historial))


def ejecutar_demostracion() -> None:
    parser = ArgumentParser(description="Demostración del planificador genético")
    parser.add_argument("--poblacion", type=int, default=24)
    parser.add_argument("--generaciones", type=int, default=30)
    parser.add_argument("--prob-cruce", type=float, default=0.85)
    parser.add_argument("--prob-mutacion", type=float, default=0.20)
    parser.add_argument("--elite", type=int, default=1)
    parser.add_argument("--semilla", type=int, default=7)
    try:
        configuracion = ConfiguracionGenetica(**vars(parser.parse_args()))
    except ValidacionError as error:
        parser.error(str(error))

    escenario = Escenario("GA", "Demostración genética")
    inicio = datetime(2026, 12, 1, 8)
    fin = inicio + timedelta(hours=8)
    escenario.agregar_recurso(RecursoHumano(
        "R1", "Recurso inmediato", 1, [Intervalo(inicio, fin)], 100, ("redes",),
    ))
    escenario.agregar_recurso(RecursoHumano(
        "R2", "Recurso económico", 1,
        [Intervalo(inicio + timedelta(hours=1), fin)], 45, ("redes",),
    ))
    for id_actividad, dependencias in (("A1", ()), ("A2", ()), ("A3", ("A1",))):
        escenario.agregar_actividad(Actividad(
            id_actividad, id_actividad, 2, "ALTA", inicio, fin, 1,
            ("redes",), dependencias,
        ))

    resultado = planificar_genetico(escenario, configuracion)
    inicial = planificar_greedy(escenario).metricas
    print(f"Plan inicial (greedy): {inicial.actividades_pendientes} pendientes, "
          f"{inicial.retraso_total_horas:.2f} h de retraso, costo {inicial.costo_total:.2f}")
    print("Generación | Pendientes | Retraso (h) | Costo")
    for generacion, (pendientes, retraso, costo) in enumerate(resultado.historial):
        print(f"{generacion:10} | {pendientes:10} | {retraso:11.2f} | {costo:.2f}")
    print("\nMejor planificación")
    for asignacion in resultado.asignaciones:
        recursos = ", ".join(asignacion.recursos_ids)
        print(f"{asignacion.actividad_id}: {asignacion.inicio:%H:%M} a "
              f"{asignacion.fin:%H:%M} | {recursos} | costo {asignacion.costo:.2f}")
    for pendiente in resultado.plan.pendientes:
        print(f"Pendiente {pendiente.actividad_id}: {pendiente.motivo}")


if __name__ == "__main__":
    ejecutar_demostracion()
