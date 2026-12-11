"""Capa de integración: conecta los módulos de todo el equipo (Persona 6).

No hace entrada ni salida por consola, de modo que la interfaz puede cambiar
(consola, Streamlit, pruebas) sin tocar reglas ni algoritmos.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter

from . import functional as fn
from .comparison import comparar_resultados
from .excepciones import ValidacionError
from .fitness import calcular_fitness
from .genetic_algorithm import ConfiguracionGenetica, ResultadoGenetico, planificar_genetico
from .greedy import ResultadoGreedy, planificar_greedy
from .metrics import calcular_metricas
from .models import Escenario
from .parallel import EvaluadorGenetico, EvaluadorPlanificacion, EvaluadorReglas, generar_semillas
from .performance import InformeComparacion, comparar
from .persistence import Ejecucion
from .reports import ReporteValidacion
from .rules_engine import MotorReglas
from .scenarios import huella_escenario

CRITERIO_INICIAL = "prioridad descendente, fecha límite ascendente, ID ascendente"


def _verificar_escenario(escenario: Escenario | None) -> Escenario:
    if escenario is None:
        raise ValidacionError("escenario", "Debe cargar o generar un escenario")
    if not escenario.actividades or not escenario.recursos:
        raise ValidacionError("escenario", "el escenario no tiene recursos o actividades")
    if not any(r.esta_activo() for r in escenario.recursos):
        raise ValidacionError("escenario", "no hay recursos activos")
    return escenario


# --------------------------------------------------------------------------
# Ejecución de algoritmos
# --------------------------------------------------------------------------

def _ejecucion_desde_plan(
    algoritmo: str,
    escenario: Escenario,
    plan: ResultadoGreedy,
    tiempo: float,
    parametros: Mapping[str, object],
    semilla: int | None,
    historial: tuple[tuple[float, ...], ...] = (),
) -> Ejecucion:
    aptitud = calcular_fitness(plan.metricas)
    return Ejecucion(
        algoritmo=algoritmo,
        escenario_id=escenario.id,
        escenario_huella=huella_escenario(escenario),
        semilla=semilla,
        parametros=dict(parametros),
        asignaciones=plan.asignaciones,
        pendientes=tuple((p.actividad_id, p.motivo) for p in plan.pendientes),
        metricas=plan.metricas.a_dict(),
        reporte=plan.reporte.a_dict(),
        tiempo_segundos=tiempo,
        aptitud=tuple(aptitud) if aptitud is not None else None,
        historial=historial,
    )


def ejecutar_inicial(escenario: Escenario | None, motor: MotorReglas | None = None) -> Ejecucion:
    """RF-04: algoritmo greedy de la Persona 3, midiendo el tiempo de cómputo."""
    escenario = _verificar_escenario(escenario)
    inicio = perf_counter()
    plan = planificar_greedy(escenario, motor=motor)
    tiempo = perf_counter() - inicio
    return _ejecucion_desde_plan(
        "INICIAL", escenario, plan, tiempo, {"criterio": CRITERIO_INICIAL}, escenario.semilla,
    )


def ejecutar_genetico(
    escenario: Escenario | None,
    configuracion: ConfiguracionGenetica | None = None,
    motor: MotorReglas | None = None,
) -> tuple[Ejecucion, ResultadoGenetico]:
    """RF-05: algoritmo genético de la Persona 4."""
    escenario = _verificar_escenario(escenario)
    config = configuracion if configuracion is not None else ConfiguracionGenetica()
    semilla = config.semilla if config.semilla is not None else escenario.semilla
    inicio = perf_counter()
    resultado = planificar_genetico(escenario, config, motor=motor)
    tiempo = perf_counter() - inicio
    parametros = {
        "poblacion": config.poblacion,
        "generaciones": config.generaciones,
        "prob_cruce": config.prob_cruce,
        "prob_mutacion": config.prob_mutacion,
        "elite": config.elite,
        "semilla": semilla,
        "generaciones_ejecutadas": len(resultado.historial) - 1,
    }
    ejecucion = _ejecucion_desde_plan(
        "GENETICO", escenario, resultado.plan, tiempo, parametros, semilla,
        tuple(tuple(h) for h in resultado.historial),
    )
    return ejecucion, resultado


def configuracion_desde_parametros(parametros: Mapping[str, object]) -> ConfiguracionGenetica:
    campos = ("poblacion", "generaciones", "prob_cruce", "prob_mutacion", "elite", "semilla")
    return ConfiguracionGenetica(**{c: parametros[c] for c in campos if c in parametros})


def ejecutar_de_nuevo(escenario: Escenario, ejecucion: Ejecucion) -> Ejecucion:
    """Repetir una ejecución guardada con los mismos parámetros (reproducibilidad)."""
    if ejecucion.algoritmo == "INICIAL":
        return ejecutar_inicial(escenario)
    if ejecucion.algoritmo == "GENETICO":
        return ejecutar_genetico(escenario, configuracion_desde_parametros(ejecucion.parametros))[0]
    raise ValidacionError("algoritmo", f"desconocido: {ejecucion.algoritmo}")


def mismos_resultados(a: Ejecucion, b: Ejecucion) -> bool:
    return a.asignaciones == b.asignaciones and dict(a.metricas) == dict(b.metricas)


# --------------------------------------------------------------------------
# Validación (RF-03)
# --------------------------------------------------------------------------

def validar_ejecucion(
    escenario: Escenario, ejecucion: Ejecucion, motor: MotorReglas | None = None
) -> ReporteValidacion:
    """Inspecciona el plan guardado con el motor de la Persona 2; no lo modifica."""
    return (motor if motor is not None else MotorReglas()).validar(escenario, ejecucion.asignaciones)


def incidencias_por_tipo(reporte: Mapping[str, object]) -> dict[str, int]:
    return dict(Counter(str(i["codigo"]) for i in reporte.get("incidencias", ())))


# --------------------------------------------------------------------------
# Comparación detallada (RF-09)
# --------------------------------------------------------------------------

# (clave, etiqueta, sentido): +1 = mayor es mejor, -1 = menor es mejor, 0 = neutral.
INDICADORES: tuple[tuple[str, str, int], ...] = (
    ("asignadas", "Actividades asignadas", +1),
    ("pendientes", "Actividades pendientes", -1),
    ("costo", "Costo total (₡)", -1),
    ("retraso", "Retraso acumulado (h)", -1),
    ("retrasadas", "Actividades retrasadas", -1),
    ("recursos_usados", "Recursos utilizados", 0),
    ("utilizacion", "Utilización media (%)", +1),
    ("violaciones", "Violaciones de reglas", -1),
    ("tiempo", "Tiempo de cómputo (s)", -1),
)


def indicadores(escenario: Escenario, ejecucion: Ejecucion) -> dict[str, object]:
    m = ejecucion.metricas
    usados = sorted({r for a in ejecucion.asignaciones for r in a.recursos_ids})
    utilizacion = fn.utilizacion_por_recurso(ejecucion.asignaciones, escenario.recursos)
    activos = [r.id for r in escenario.recursos if r.esta_activo()]
    media = (sum(utilizacion.get(r, 0.0) for r in activos) / len(activos) * 100) if activos else 0.0
    return {
        "asignadas": m["actividades_asignadas"],
        "pendientes": m["actividades_pendientes"],
        "costo": m["costo_total"],
        "retraso": m["retraso_total_horas"],
        "retrasadas": m["actividades_retrasadas"],
        "recursos_usados": len(usados),
        "utilizacion": media,
        "violaciones": m["total_incidencias"],
        "violaciones_por_tipo": incidencias_por_tipo(ejecucion.reporte),
        "tiempo": ejecucion.tiempo_segundos,
        "aptitud": ejecucion.aptitud,
        "factible": m["factible"],
    }


@dataclass(frozen=True, slots=True)
class FilaComparacion:
    indicador: str
    valor_a: float
    valor_b: float
    diferencia: float
    porcentaje: float | None
    interpretacion: str


@dataclass(frozen=True, slots=True)
class ComparacionDetallada:
    ejecucion_a: str
    ejecucion_b: str
    filas: tuple[FilaComparacion, ...]
    ganador: str
    factible_a: bool
    factible_b: bool
    aptitud_a: tuple[float, ...] | None
    aptitud_b: tuple[float, ...] | None
    violaciones_a: Mapping[str, int]
    violaciones_b: Mapping[str, int]
    advertencias: tuple[str, ...]


def _interpretar(diferencia: float, sentido: int) -> str:
    if abs(diferencia) < 1e-9:
        return "no cambió"
    if sentido == 0:
        return "aumentó" if diferencia > 0 else "disminuyó"
    return "mejoró" if diferencia * sentido > 0 else "empeoró"


def comparar_ejecuciones(
    escenario: Escenario, a: Ejecucion, b: Ejecucion
) -> ComparacionDetallada:
    """Tabla A / B / diferencia. B se compara contra A (diferencia = B − A)."""
    if a.escenario_huella != b.escenario_huella:
        raise ValidacionError(
            "comparacion",
            "las ejecuciones usan escenarios distintos; la comparación no es válida",
        )
    if huella_escenario(escenario) != a.escenario_huella:
        raise ValidacionError("escenario", "no corresponde a las ejecuciones comparadas")
    ia, ib = indicadores(escenario, a), indicadores(escenario, b)
    filas = []
    for clave, etiqueta, sentido in INDICADORES:
        va, vb = float(ia[clave]), float(ib[clave])
        diferencia = vb - va
        porcentaje = (diferencia / va * 100) if va else None
        filas.append(FilaComparacion(etiqueta, va, vb, diferencia, porcentaje,
                                     _interpretar(diferencia, sentido)))

    # El ganador usa el criterio explícito de la Persona 3.
    ganador = comparar_resultados(
        escenario, a.asignaciones, b.asignaciones,
        tiempo_inicial_segundos=a.tiempo_segundos, tiempo_genetico_segundos=b.tiempo_segundos,
    ).ganador
    ganador = {"INICIAL": a.id or "A", "GENETICO": b.id or "B"}.get(ganador, ganador)

    advertencias = []
    if ib["costo"] < ia["costo"] and ib["pendientes"] > ia["pendientes"]:
        advertencias.append(
            "B cuesta menos, pero deja más actividades sin asignar: no es globalmente mejor."
        )
    if ib["costo"] < ia["costo"] and ib["retraso"] > ia["retraso"]:
        advertencias.append("B ahorra costo a cambio de más horas de retraso.")
    if ia["costo"] < ib["costo"] and ia["pendientes"] > ib["pendientes"]:
        advertencias.append(
            "A cuesta menos, pero deja más actividades sin asignar: no es globalmente mejor."
        )
    if not ia["factible"] or not ib["factible"]:
        advertencias.append("Al menos un plan es NO FACTIBLE; no puede considerarse válido.")
    return ComparacionDetallada(
        a.id, b.id, tuple(filas), ganador, ia["factible"], ib["factible"],
        ia["aptitud"], ib["aptitud"], ia["violaciones_por_tipo"], ib["violaciones_por_tipo"],
        tuple(advertencias),
    )


def ahorro_frente_a_inicial(escenario: Escenario, genetico: Ejecucion) -> dict[str, object]:
    """RF-05: comparar el genético contra el greedy sobre el mismo escenario."""
    base = calcular_metricas(escenario, planificar_greedy(escenario).asignaciones)
    g = genetico.metricas
    misma_cobertura = (
        g["actividades_pendientes"] == base.actividades_pendientes
        and g["retraso_total_horas"] == base.retraso_total_horas
    )
    ahorro = base.costo_total - g["costo_total"]
    return {
        "costo_inicial": base.costo_total,
        "costo_genetico": g["costo_total"],
        "ahorro": ahorro,
        "porcentaje": (ahorro / base.costo_total * 100) if base.costo_total else None,
        "pendientes_inicial": base.actividades_pendientes,
        "pendientes_genetico": g["actividades_pendientes"],
        "retraso_inicial": base.retraso_total_horas,
        "retraso_genetico": g["retraso_total_horas"],
        "misma_cobertura": misma_cobertura,
        "mejoro": calcular_fitness(base) is not None and genetico.aptitud is not None
        and tuple(genetico.aptitud) < calcular_fitness(base),
    }


# --------------------------------------------------------------------------
# Análisis funcional (RF-06)
# --------------------------------------------------------------------------

def analisis_funcional(escenario: Escenario, ejecucion: Ejecucion | None) -> dict[str, object]:
    asignaciones = ejecucion.asignaciones if ejecucion is not None else ()
    return fn.resumen_ejecucion(asignaciones, escenario)


def equivalencias_funcional_imperativo(escenario: Escenario, ejecucion: Ejecucion | None) -> list[tuple[str, bool]]:
    """Las tres operaciones de la Persona 5 en versión funcional e imperativa."""
    costos = [a.costo for a in ejecucion.asignaciones] if ejecucion is not None else []
    return [
        ("Filtrar recursos activos",
         fn.filtrar_activos_funcional(escenario.recursos)
         == fn.filtrar_activos_imperativo(escenario.recursos)),
        ("Calcular costo total",
         abs(fn.costo_total_funcional(costos) - fn.costo_total_imperativo(costos)) < 1e-6),
        ("Agrupar actividades por prioridad",
         fn.agrupar_por_prioridad_funcional(escenario.actividades)
         == fn.agrupar_por_prioridad_imperativo(escenario.actividades)),
    ]


# --------------------------------------------------------------------------
# Paralelismo (RF-07)
# --------------------------------------------------------------------------

CARGAS_PARALELAS = ("sintetica", "reglas", "genetico")


def prueba_paralela(
    escenario: Escenario | None,
    evaluaciones: int,
    procesos: int,
    semilla: int,
    carga: str = "reglas",
    repeticiones: int = 3,
) -> InformeComparacion:
    """Mismas evaluaciones y semillas en modo secuencial y paralelo (Persona 5)."""
    escenario = _verificar_escenario(escenario)
    if carga == "sintetica":
        evaluador = EvaluadorPlanificacion(escenario)
    elif carga == "reglas":
        evaluador = EvaluadorReglas(escenario)
    elif carga == "genetico":
        evaluador = EvaluadorGenetico(escenario)
    else:
        raise ValidacionError("carga", f"debe ser una de {', '.join(CARGAS_PARALELAS)}")
    return comparar(evaluador, generar_semillas(evaluaciones, semilla), procesos, repeticiones)
